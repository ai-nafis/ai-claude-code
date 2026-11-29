"""Demo entry point for the Multi-Tool Agent with Escalation Logic.

Run with:

    python3 -m multi_tool_agent.main

(Uses the deterministic SimulatedModel, so no Anthropic API key is required.)
"""

from __future__ import annotations

from multi_tool_agent.agent import MultiToolAgent, SimulatedModel
from multi_tool_agent.hooks import EscalationHook
import multi_tool_agent.tools as t


def demo(label: str, agent: MultiToolAgent, message: str) -> None:
    print(f"\n{'=' * 70}\n{label}\n{'=' * 70}")
    print(f"User: {message}\n")
    out = agent.run(message)
    print(f"Agent: {out['response']}\n")
    print(f"(steps={out['steps']}, events={[e['event'] for e in out['history']]})")


def reset_state() -> None:
    t._ACCOUNTS.clear()
    t._ACCOUNTS.update(
        {
            "acc_1001": {"owner": "user_a", "currency": "USD", "balance": 5_000.0, "status": "active"},
            "acc_1002": {"owner": "user_a", "currency": "USD", "balance": 1_250.0, "status": "active"},
            "acc_1003": {"owner": "user_b", "currency": "USD", "balance": 3_400.0, "status": "active"},
        }
    )
    t._TRANSIENT_CALL_COUNT.clear()


def main() -> None:
    reset_state()
    registry = t.default_registry

    print("Multi-Tool Agent with Escalation Logic (demo)")
    print("Tools:", [tool["name"] for tool in registry.list_mcp()])

    # 1. Normal balance check (exercises transient retry).
    agent = MultiToolAgent(
        model=SimulatedModel(registry), registry=registry, hook=EscalationHook(threshold=1000.0)
    )
    demo("1. Balance check (transient error -> retry -> success)", agent, "What is the balance of acc_1001?")

    # 2. Multi-concern message (balance + internal transfer).
    reset_state()
    agent = MultiToolAgent(
        model=SimulatedModel(registry), registry=registry, hook=EscalationHook(threshold=1000.0)
    )
    demo(
        "2. Multi-concern (balance check + internal transfer)",
        agent,
        "Check balance of acc_1001 and transfer 200 from acc_1001 to acc_1002",
    )

    # 3. Escalation hook blocks a large transfer.
    reset_state()
    agent = MultiToolAgent(
        model=SimulatedModel(registry), registry=registry, hook=EscalationHook(threshold=100.0)
    )
    demo(
        "3. Escalation hook (transfer above threshold blocked)",
        agent,
        "Transfer 250 from acc_1001 to acc_1002",
    )

    # 4. Validation error (insufficient funds, not retried).
    reset_state()
    agent = MultiToolAgent(
        model=SimulatedModel(registry), registry=registry, hook=EscalationHook(threshold=999999.0)
    )
    demo(
        "4. Validation error (insufficient funds, explained not retried)",
        agent,
        "Transfer 9000 from acc_1001 to acc_1002",
    )

    # 5. Permission error (transfer between different owners).
    reset_state()
    agent = MultiToolAgent(
        model=SimulatedModel(registry), registry=registry, hook=EscalationHook(threshold=999999.0)
    )
    demo(
        "5. Permission error (different owners, explained)",
        agent,
        "Transfer 100 from acc_1001 to acc_1003",
    )

    # 6. Block account.
    reset_state()
    agent = MultiToolAgent(
        model=SimulatedModel(registry), registry=registry, hook=EscalationHook(threshold=999999.0)
    )
    demo(
        "6. Block account (permission-sensitive action)",
        agent,
        "Block account acc_1001 due to suspected fraud",
    )


if __name__ == "__main__":
    main()
