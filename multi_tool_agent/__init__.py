"""Multi-Tool Agent with Escalation Logic.

A demonstration of an agentic loop with MCP-style tool integration,
structured error handling, and an escalation hook that blocks operations
above a configurable threshold amount.
"""
from .errors import StructuredToolError, ErrorCategory
from .tools import (
    ToolRegistry,
    default_registry,
    check_account_balance_handler,
    transfer_funds_handler,
    send_payment_handler,
    block_account_handler,
)
from .hooks import EscalationHook, EscalationRecord
from .agent import MultiToolAgent, SimulatedModel, AnthropicModel, ModelResponse

__all__ = [
    "StructuredToolError",
    "ErrorCategory",
    "ToolRegistry",
    "default_registry",
    "check_account_balance_handler",
    "transfer_funds_handler",
    "send_payment_handler",
    "block_account_handler",
    "EscalationHook",
    "EscalationRecord",
    "MultiToolAgent",
    "SimulatedModel",
    "AnthropicModel",
    "ModelResponse",
]
