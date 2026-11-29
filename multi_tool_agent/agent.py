"""The agentic loop.

Drives a conversation with a model, dispatching tool calls, handling structured
errors (with retry for transient errors), applying the escalation hook, and
presenting the final response when ``stop_reason`` is ``"end_turn"``.

The loop is decoupled from any specific model provider: supply any callable that
conforms to :class:`Model` and it will work. A deterministic :class:`SimulatedModel`
is included so the whole flow can be exercised without an API key; an
:class:`AnthropicModel` wrapper is provided for real Claude usage.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence

from .errors import (
    ErrorCategory,
    StructuredToolError,
    permission_error,
    transient_error,
    validation_error,
)
from .hooks import EscalationHook, EscalationRecord
from .tools import ToolRegistry

MAX_TOOL_STEPS = 10
MAX_TRANSIENT_RETRIES = 2
MONEY_MOVING_TOOLS = {"transfer_funds", "send_payment"}


# ---------------------------------------------------------------------------
# Model abstraction
# ---------------------------------------------------------------------------


@dataclass
class ModelResponse:
    """Normalized response from a model."""

    stop_reason: str  # "tool_use" | "end_turn" | "max_tokens" | "stop_sequence"
    content: List[Dict[str, Any]]  # list of content blocks (text / tool_use)
    raw: Any = None


Model = Callable[[List[Dict[str, Any]], List[Dict[str, Any]]], ModelResponse]
"""model(messages, tools) -> ModelResponse"""



# ---------------------------------------------------------------------------
# Structured error injection into the conversation
# ---------------------------------------------------------------------------


def _tool_result_block(tool_use_id: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """Build a tool_result content block to feed back to the model."""
    return {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": result,
        "is_error": bool(result.get("error")),
    }


def _error_result_block(tool_use_id: str, error: StructuredToolError) -> Dict[str, Any]:
    return _tool_result_block(tool_use_id, error.to_dict())


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------


class MultiToolAgent:
    """Agentic loop with tool integration, structured errors, and escalation."""

    def __init__(
        self,
        model: Model,
        registry: ToolRegistry,
        hook: Optional[EscalationHook] = None,
        max_tool_steps: int = MAX_TOOL_STEPS,
        max_transient_retries: int = MAX_TRANSIENT_RETRIES,
        system_prompt: Optional[str] = None,
    ) -> None:
        self.model = model
        self.registry = registry
        self.hook = hook or EscalationHook()
        self.max_tool_steps = max_tool_steps
        self.max_transient_retries = max_transient_retries
        self.system_prompt = system_prompt or self._default_system_prompt()
        self.history: List[Dict[str, Any]] = []

    @staticmethod
    def _default_system_prompt() -> str:
        return (
            "You are a helpful banking assistant. You have access to tools for "
            "checking account balances, transferring funds between your own "
            "accounts, sending payments to external payees, and blocking accounts. "
            "\n\nTool selection rules:\n"
            "- Use check_account_balance to check an account's balance/status.\n"
            "- Use transfer_funds to move money between TWO of YOUR OWN accounts.\n"
            "- Use send_payment to pay an EXTERNAL third party (not your own account).\n"
            "- Use block_account only when the user explicitly asks to block an account.\n"
            "\nIf a request contains multiple concerns, handle each one and then "
            "synthesize a single unified answer. If a tool returns an error, "
            "explain it plainly to the user rather than blindly retrying. Never "
            "ask the user for information you can obtain with a tool."
        )

    def run(self, user_message: str) -> Dict[str, Any]:
        """Run the agentic loop for a single user message.

        Returns a dict with the final response text and metadata about the
        conversation (tool calls, errors, escalations).
        """
        messages: List[Dict[str, Any]] = [
            {"role": "user", "content": user_message}
        ]
        tools = self.registry.list_mcp()

        final_text: Optional[str] = None
        step = 0

        while step < self.max_tool_steps:
            step += 1
            response = self.model(messages, tools)

            assistant_content = list(response.content)
            messages.append({"role": "assistant", "content": assistant_content})

            tool_use_blocks = [b for b in assistant_content if b.get("type") == "tool_use"]

            if response.stop_reason == "end_turn" or not tool_use_blocks:
                final_text = self._extract_text(assistant_content)
                break

            # stop_reason == "tool_use": execute each tool call.
            tool_result_blocks: List[Dict[str, Any]] = []
            for block in tool_use_blocks:
                result_block = self._execute_one_tool(block)
                tool_result_blocks.append(result_block)

            if tool_result_blocks:
                messages.append({"role": "user", "content": tool_result_blocks})

        if final_text is None:
            final_text = (
                "I wasn't able to complete your request within the available steps. "
                "Please try again or contact support."
            )

        return {
            "response": final_text,
            "steps": step,
            "history": self.history,
        }

    def _execute_one_tool(self, block: Dict[str, Any]) -> Dict[str, Any]:
        tool_use_id = block.get("id")
        tool_name = block.get("name")
        arguments = block.get("input", {}) or {}

        self.history.append(
            {"event": "tool_call", "tool": tool_name, "input": arguments}
        )

        # 1) Escalation hook interception (business rule).
        escalation = self.hook.intercept(tool_name, arguments)
        if escalation is not None:
            self.history.append(
                {"event": "escalation", "tool": tool_name, "record": escalation.get("escalationRecord")}
            )
            return _tool_result_block(tool_use_id, escalation)

        # 2) Execute the tool, retrying transient errors.
        last_error: Optional[StructuredToolError] = None
        for attempt in range(1, self.max_transient_retries + 2):
            try:
                result = self.registry.call(tool_name, arguments)
                self.history.append(
                    {"event": "tool_success", "tool": tool_name, "attempt": attempt, "output": result}
                )
                return _tool_result_block(tool_use_id, result)
            except StructuredToolError as exc:
                last_error = exc
                self.history.append(
                    {"event": "tool_error", "tool": tool_name, "attempt": attempt, "error": exc.to_dict()}
                )
                if exc.error_category == ErrorCategory.TRANSIENT and exc.is_retryable and attempt <= self.max_transient_retries:
                    wait = exc.retry_after or 0.5
                    time.sleep(min(wait, 2.0))
                    continue
                break
            except Exception as exc:  # pragma: no cover - defensive
                last_error = StructuredToolError(
                    error_category=ErrorCategory.TRANSIENT,
                    is_retryable=True,
                    message=f"Unexpected error executing {tool_name}: {exc}",
                    tool_name=tool_name,
                )
                self.history.append(
                    {"event": "tool_error", "tool": tool_name, "error": last_error.to_dict()}
                )
                break

        return _error_result_block(tool_use_id, last_error or StructuredToolError(
            error_category=ErrorCategory.TRANSIENT,
            is_retryable=False,
            message=f"Tool {tool_name} failed.",
            tool_name=tool_name,
        ))

    @staticmethod
    def _extract_text(content: Sequence[Dict[str, Any]]) -> str:
        parts = [b.get("text", "") for b in content if b.get("type") == "text" and b.get("text")]
        return "\n".join(parts).strip() or "(no response)"



# ---------------------------------------------------------------------------
# Deterministic simulated model (no API key required)
# ---------------------------------------------------------------------------


class SimulatedModel:
    """A deterministic stand-in model for testing/demo purposes.

    It parses the user message for intent keywords and emits tool_use blocks
    (one per detected concern) or an end_turn text response. It respects the
    structured errors returned in tool_results and synthesizes an explanation
    rather than issuing more calls once errors are present.
    """

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry
        self.call_count = 0

    def __call__(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> ModelResponse:
        self.call_count += 1

        # If the latest user turn is a set of tool results, we have already acted
        # on the original request. Synthesize a final answer instead of re-mapping
        # the result JSON (which could contain keywords that trigger more calls).
        latest_user = None
        for m in reversed(messages):
            if m.get("role") == "user":
                latest_user = m
                break
        if latest_user is not None and isinstance(latest_user.get("content"), list):
            return ModelResponse(
                stop_reason="end_turn",
                content=[{"type": "text", "text": self._synthesize(latest_user["content"])}],
            )

        user_text = self._latest_user_text(messages)

        if self._has_error_results(messages):
            return ModelResponse(
                stop_reason="end_turn",
                content=[{"type": "text", "text": self._explain_errors(messages)}],
            )

        concerns = self._split_concerns(user_text)

        tool_use_blocks: List[Dict[str, Any]] = []
        for concern in concerns:
            block = self._map_concern_to_tool(concern)
            if block is not None:
                tool_use_blocks.append(block)

        if tool_use_blocks:
            return ModelResponse(stop_reason="tool_use", content=tool_use_blocks)

        return ModelResponse(
            stop_reason="end_turn",
            content=[{"type": "text", "text": self._fallback_text(user_text)}],
        )

    def _synthesize(self, tool_results: List[Dict[str, Any]]) -> str:
        """Build a unified, human-readable answer from a list of tool results."""
        lines = []
        for c in tool_results:
            if not isinstance(c, dict) or c.get("type") != "tool_result":
                continue
            content = c.get("content")
            if not isinstance(content, dict):
                continue
            if content.get("escalated") is True:
                rec = content.get("escalationRecord", {})
                lines.append(
                    f"\u26a0 {content.get('tool', 'a tool')}: {content.get('message')} "
                    f"(amount {rec.get('amount')} {rec.get('currency')} >= threshold {rec.get('threshold')})."
                )
                continue
            if content.get("error"):
                lines.append(
                    f"\u2717 {content.get('tool', 'a tool')}: {content.get('message')}"
                )
                continue
            t = content.get("type")
            if t == "internal_transfer":
                lines.append(
                    f"Transferred {content.get('amount')} {content.get('currency')} from "
                    f"{content.get('fromAccount')} to {content.get('toAccount')} "
                    f"(reference {content.get('transferId')}). New balances: source "
                    f"{content.get('newSourceBalance')}, destination "
                    f"{content.get('newDestinationBalance')}."
                )
            elif t == "external_payment":
                lines.append(
                    f"Sent {content.get('amount')} {content.get('currency')} to "
                    f"{content.get('payee')} from {content.get('fromAccount')} "
                    f"(reference {content.get('paymentId')}). New balance: "
                    f"{content.get('newBalance')}."
                )
            elif content.get("status") == "blocked":
                lines.append(
                    f"Account {content.get('accountId')} is now blocked. "
                    f"Reason: {content.get('reason')}."
                )
                continue
            elif t is None and "accountId" in content:
                lines.append(
                    f"Account {content.get('accountId')} balance: "
                    f"{content.get('balance')} {content.get('currency')} "
                    f"(status: {content.get('status')})."
                )
            else:
                lines.append(str(content))
        if not lines:
            return "I've processed your request. Let me know if you need anything else."
        return "Here is a summary of what I found / did:\n" + "\n".join(lines)

    @staticmethod
    def _latest_user_text(messages: List[Dict[str, Any]]) -> str:

        for m in reversed(messages):
            if m.get("role") == "user":
                content = m.get("content")
                if isinstance(content, str):
                    return content
                if isinstance(content, list):
                    parts = []
                    for c in content:
                        if isinstance(c, dict):
                            if c.get("type") == "text":
                                parts.append(c.get("text", ""))
                            elif c.get("type") == "tool_result":
                                parts.append(f"[tool_result: {c.get('content')}]")
                    return "\n".join(parts)
        return ""

    @staticmethod
    def _has_error_results(messages: List[Dict[str, Any]]) -> bool:
        for m in messages:
            if m.get("role") == "user" and isinstance(m.get("content"), list):
                for c in m["content"]:
                    if isinstance(c, dict) and c.get("type") == "tool_result":
                        content = c.get("content")
                        if isinstance(content, dict) and content.get("error"):
                            return True
        return False

    def _explain_errors(self, messages: List[Dict[str, Any]]) -> str:
        explanations = []
        for m in messages:
            if m.get("role") == "user" and isinstance(m.get("content"), list):
                for c in m["content"]:
                    if isinstance(c, dict) and c.get("type") == "tool_result":
                        content = c.get("content")
                        if isinstance(content, dict) and content.get("error"):
                            explanations.append(
                                f"- {content.get('tool', 'a tool')}: {content.get('message')}"
                            )
        if explanations:
            return (
                "Here is a summary of what I found while handling your request:\n"
                + "\n".join(explanations)
                + "\n\nLet me know if you'd like to adjust anything."
            )
        return "I've processed your request. Let me know if you need anything else."


    @staticmethod
    def _split_concerns(text: str) -> List[str]:
        import re
        parts = re.split(r"\b(?: and then |, then |; | and | also )\b", text, flags=re.I)
        parts = [p.strip() for p in parts if p.strip()]
        return parts or [text.strip()]

    def _map_concern_to_tool(self, concern: str) -> Optional[Dict[str, Any]]:
        t = concern.lower()

        if "block" in t and ("account" in t or "freeze" in t):
            import re
            m = re.search(r"acc_\d+", t)
            return {
                "type": "tool_use",
                "id": f"to_use_{self.call_count}",
                "name": "block_account",
                "input": {"account_id": m.group(0) if m else "acc_1001", "reason": concern},
            }

        if any(w in t for w in ("balance", "how much", "checking account", "savings account")):
            import re
            m = re.search(r"acc_\d+", t)
            return {
                "type": "tool_use",
                "id": f"to_use_{self.call_count}",
                "name": "check_account_balance",
                "input": {"account_id": m.group(0) if m else "acc_1001"},
            }

        if any(w in t for w in ("transfer", "move")) and any(w in t for w in ("from", "to")):
            import re
            accounts = re.findall(r"acc_\d+", t)
            amt = self._extract_amount(t)
            if len(accounts) >= 2 and amt is not None:
                return {
                    "type": "tool_use",
                    "id": f"to_use_{self.call_count}",
                    "name": "transfer_funds",
                    "input": {"from_account": accounts[0], "to_account": accounts[1], "amount": amt},
                }

        if any(w in t for w in ("pay", "payment", "send")) and "transfer" not in t and "move" not in t:
            import re
            amt = self._extract_amount(t)
            if amt is not None:
                payee = "external payee"
                m = re.search(r"pay ([A-Za-z0-9 ]+?)(?:\s+\$|\s+\d|\s+from|\s+and|$)", t)
                if m:
                    payee = m.group(1).strip()
                return {
                    "type": "tool_use",
                    "id": f"to_use_{self.call_count}",
                    "name": "send_payment",
                    "input": {"payee": payee, "amount": amt},
                }

        return None

    @staticmethod
    def _extract_amount(text: str):
        import re
        m = re.search(r"\$?(\d+(?:\.\d+)?)", text)
        return float(m.group(1)) if m else None

    def _fallback_text(self, user_text: str) -> str:
        return (
            "I received your message but wasn't able to map it to a specific banking action. "
            f"You said: {user_text}"
        )



# ---------------------------------------------------------------------------
# Anthropic model wrapper (optional, requires ANTHROPIC_API_KEY)
# ---------------------------------------------------------------------------


class AnthropicModel:
    """Thin wrapper around the Anthropic Messages API conforming to ``Model``."""

    def __init__(self, client, model_name: str = "claude-3-5-sonnet-20241022") -> None:
        self.client = client
        self.model_name = model_name

    def __call__(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> ModelResponse:
        system_msgs = [m for m in messages if m.get("role") == "system"]
        conv = [m for m in messages if m.get("role") != "system"]
        system = system_msgs[-1]["content"] if system_msgs else ""

        response = self.client.messages.create(
            model=self.model_name,
            system=system,
            messages=conv,
            tools=tools,
            max_tokens=1024,
        )

        content = []
        for block in response.content:
            content.append({"type": block.type, **{k: v for k, v in block.model_dump().items() if k != "type"}})

        return ModelResponse(
            stop_reason=response.stop_reason or "end_turn",
            content=content,
            raw=response,
        )

