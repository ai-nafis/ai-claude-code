"""Programmatic hook that intercepts tool calls to enforce business rules.

The :class:`EscalationHook` is a ``before_tool_call`` interceptor. When a
money-moving operation exceeds a configurable threshold amount, the hook blocks
the tool from executing and instead returns an escalation payload describing why
the request was redirected to an escalation workflow.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .errors import permission_error


@dataclass
class EscalationRecord:
    """A record of an escalation triggered by the hook."""

    tool_name: str
    arguments: Dict[str, Any]
    reason: str
    threshold: float
    amount: Optional[float]


@dataclass
class EscalationHook:
    """Intercepts tool calls and enforces a threshold business rule.

    Parameters
    ----------
    threshold:
        Maximum amount (in the operation's currency) allowed to proceed without
        escalation. Operations at or above this amount are blocked.
    blocked_tools:
        Set of tool names subject to the threshold check (default: the two
        money-moving tools).
    on_escalate:
        Optional callback invoked with the :class:`EscalationRecord` whenever an
        escalation occurs (e.g. to notify a human agent or write to an audit log).
    """

    threshold: float = 2_000.0
    blocked_tools: set = field(default_factory=lambda: {"transfer_funds", "send_payment"})
    on_escalate: Optional[Callable[[EscalationRecord], None]] = None

    # ------------------------------------------------------------------
    # Hook entry point: called by the agent before dispatching a tool.
    # ------------------------------------------------------------------
    def intercept(self, tool_name: str, arguments: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Run the hook before a tool call.

        Returns ``None`` when the call is allowed to proceed. Returns an
        escalation payload dict when the call must be blocked and redirected to
        the escalation workflow.
        """
        if tool_name not in self.blocked_tools:
            return None

        amount = self._extract_amount(arguments)
        currency = arguments.get("currency", "USD")

        if amount is not None and amount >= self.threshold:
            record = EscalationRecord(
                tool_name=tool_name,
                arguments=arguments,
                reason=(
                    f"Operation amount {amount} {currency} meets or exceeds the "
                    f"escalation threshold of {self.threshold} {currency}. "
                    "Redirecting to escalation workflow for manual review."
                ),
                threshold=self.threshold,
                amount=amount,
            )
            if self.on_escalate is not None:
                try:
                    self.on_escalate(record)
                except Exception:
                    # Never let a notification callback break the agent loop.
                    pass

            return {
                "escalated": True,
                "errorCategory": "permission",
                "isRetryable": False,
                "message": record.reason,
                "tool": tool_name,
                "escalationRecord": {
                    "tool": tool_name,
                    "amount": amount,
                    "currency": currency,
                    "threshold": self.threshold,
                    "arguments": arguments,
                },
            }

        return None

    # ------------------------------------------------------------------
    @staticmethod
    def _extract_amount(arguments: Dict[str, Any]) -> Optional[float]:
        for key in ("amount",):
            value = arguments.get(key)
            if isinstance(value, (int, float)):
                return float(value)
        return None
