"""Tests for the Multi-Tool Agent with Escalation Logic.

These tests use the deterministic SimulatedModel so no API key is required.
Shared mutable ledger state is reset before every test.
"""

from __future__ import annotations

from typing import Dict

import pytest

from multi_tool_agent.agent import MultiToolAgent, SimulatedModel
from multi_tool_agent.errors import (
    ErrorCategory,
    StructuredToolError,
    permission_error,
    transient_error,
    validation_error,
)
from multi_tool_agent.hooks import EscalationHook
import multi_tool_agent.tools as t
from multi_tool_agent.tools import default_registry

LEDGER: Dict[str, Dict] = {
    "acc_1001": {"owner": "user_a", "currency": "USD", "balance": 5_000.0, "status": "active"},
    "acc_1002": {"owner": "user_a", "currency": "USD", "balance": 1_250.0, "status": "active"},
    "acc_1003": {"owner": "user_b", "currency": "USD", "balance": 3_400.0, "status": "active"},
}


@pytest.fixture
def clean_state():
    t._ACCOUNTS.clear()
    t._ACCOUNTS.update({k: dict(v) for k, v in LEDGER.items()})
    t._TRANSIENT_CALL_COUNT.clear()
    yield


def make_agent(threshold: float = 999999.0) -> MultiToolAgent:
    return MultiToolAgent(
        model=SimulatedModel(default_registry),
        registry=default_registry,
        hook=EscalationHook(threshold=threshold),
    )


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------


def test_tool_registry_has_four_tools():
    tools = default_registry.list_mcp()
    names = {tool["name"] for tool in tools}
    assert names == {
        "check_account_balance",
        "transfer_funds",
        "send_payment",
        "block_account",
    }


def test_tool_descriptions_have_required_parts():
    for tool in default_registry.list_mcp():
        desc = tool["description"].lower()
        assert "input" in desc or "use this" in desc, f"{tool['name']} missing purpose/inputs"
        assert "boundary" in desc or "error" in desc, f"{tool['name']} missing boundary conditions"
        assert tool["inputSchema"]["type"] == "object"
        assert "required" in tool["inputSchema"]


def test_transfer_and_send_payment_descriptions_disambiguate():
    tools = {tool["name"]: tool for tool in default_registry.list_mcp()}
    transfer_desc = tools["transfer_funds"]["description"].lower()
    send_desc = tools["send_payment"]["description"].lower()
    assert "internal" in transfer_desc
    assert "external" in send_desc
    assert "payee" in send_desc
    assert "third party" in send_desc or "third-party" in send_desc
    assert "same user" in transfer_desc or "owned by the same user" in transfer_desc



# ---------------------------------------------------------------------------
# Structured errors
# ---------------------------------------------------------------------------


def test_structured_error_fields():
    err = transient_error("check_account_balance", "gateway down", retry_after=2.0, code=503)
    d = err.to_dict()
    assert d["errorCategory"] == ErrorCategory.TRANSIENT
    assert d["isRetryable"] is True
    assert d["message"] == "gateway down"
    assert d["tool"] == "check_account_balance"
    assert d["retryAfterSeconds"] == 2.0
    assert d["details"]["code"] == 503

    verr = validation_error("send_payment", "bad amount", amount=-5)
    assert verr.error_category == ErrorCategory.VALIDATION
    assert verr.is_retryable is False

    perr = permission_error("block_account", "not staff")
    assert perr.error_category == ErrorCategory.PERMISSION
    assert perr.is_retryable is False

    with pytest.raises(StructuredToolError) as excinfo:
        raise verr
    assert excinfo.value.error_category == ErrorCategory.VALIDATION



# ---------------------------------------------------------------------------
# Agentic loop: stop_reason handling
# ---------------------------------------------------------------------------


def test_agent_loop_executes_tool_then_ends_turn(clean_state):
    agent = make_agent()
    out = agent.run("What is the balance of acc_1001?")
    assert out["steps"] >= 2
    assert "5000.0" in out["response"] or "5000" in out["response"]
    events = [e["event"] for e in out["history"]]
    assert "tool_call" in events
    assert "tool_success" in events


def test_transient_error_is_retried_then_succeeds(clean_state):
    agent = make_agent()
    out = agent.run("What is the balance of acc_1001?")
    events = [e["event"] for e in out["history"]]
    assert events.count("tool_error") >= 1
    assert events.count("tool_success") >= 1
    assert "5000.0" in out["response"]


def test_validation_error_not_retried_explained(clean_state):
    agent = make_agent()
    out = agent.run("Transfer 9000 from acc_1001 to acc_1002")
    assert "Insufficient funds" in out["response"]
    for ev in out["history"]:
        if ev["event"] == "tool_error":
            err = ev["error"]
            assert "errorCategory" in err
            assert "isRetryable" in err
            assert "message" in err


def test_permission_error_not_retried_explained(clean_state):
    agent = make_agent()
    out = agent.run("Transfer 100 from acc_1001 to acc_1003")
    assert "only allowed between accounts owned by the same user" in out["response"]
    assert any(
        e["error"]["errorCategory"] == ErrorCategory.PERMISSION
        for e in out["history"]
        if e["event"] == "tool_error"
    )



# ---------------------------------------------------------------------------
# Escalation hook
# ---------------------------------------------------------------------------


def test_hook_blocks_above_threshold_and_escalates(clean_state):
    agent = MultiToolAgent(
        model=SimulatedModel(default_registry),
        registry=default_registry,
        hook=EscalationHook(threshold=100.0),
    )
    out = agent.run("Transfer 250 from acc_1001 to acc_1002")
    assert "threshold" in out["response"].lower()
    escalation_events = [e for e in out["history"] if e["event"] == "escalation"]
    assert len(escalation_events) == 1
    rec = escalation_events[0]["record"]
    assert rec["amount"] == 250.0
    assert rec["threshold"] == 100.0
    assert t._ACCOUNTS["acc_1001"]["balance"] == 5_000.0


def test_hook_allows_below_threshold(clean_state):
    agent = MultiToolAgent(
        model=SimulatedModel(default_registry),
        registry=default_registry,
        hook=EscalationHook(threshold=100.0),
    )
    out = agent.run("Transfer 50 from acc_1001 to acc_1002")
    assert "Transferred" in out["response"]
    assert t._ACCOUNTS["acc_1001"]["balance"] == 4_950.0


def test_hook_only_applies_to_money_moving_tools(clean_state):
    agent = MultiToolAgent(
        model=SimulatedModel(default_registry),
        registry=default_registry,
        hook=EscalationHook(threshold=1.0),
    )
    out = agent.run("What is the balance of acc_1001?")
    assert "5000.0" in out["response"]


# ---------------------------------------------------------------------------
# Multi-concern messages
# ---------------------------------------------------------------------------


def test_multi_concern_decomposed_and_synthesized(clean_state):
    agent = make_agent()
    out = agent.run(
        "Check balance of acc_1001 and transfer 200 from acc_1001 to acc_1002"
    )
    response = out["response"]
    assert "acc_1001" in response
    assert "5000.0" in response
    assert "Transferred" in response
    assert "4,800.0" in response or "4800.0" in response
    assert response.count("Here is a summary") == 1


# ---------------------------------------------------------------------------
# Block account tool
# ---------------------------------------------------------------------------


def test_block_account(clean_state):
    agent = make_agent()
    out = agent.run("Block account acc_1001 due to suspected fraud")
    assert "blocked" in out["response"].lower()
    assert t._ACCOUNTS["acc_1001"]["status"] == "blocked"

