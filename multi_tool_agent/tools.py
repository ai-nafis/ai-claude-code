"""MCP-style tool definitions and implementations.

Four tools are registered. Two of them - ``transfer_funds`` and
``send_payment`` - are deliberately similar (both move money) and their
descriptions are written to disambiguate purpose, inputs and boundary
conditions so the agent can select the correct one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .errors import (
    ErrorCategory,
    StructuredToolError,
    permission_error,
    transient_error,
    validation_error,
)

# ---------------------------------------------------------------------------
# Simulated backing state (stand-in for a real banking ledger)
# ---------------------------------------------------------------------------

_ACCOUNTS: Dict[str, Dict[str, Any]] = {
    "acc_1001": {"owner": "user_a", "currency": "USD", "balance": 5_000.00, "status": "active"},
    "acc_1002": {"owner": "user_a", "currency": "USD", "balance": 1_250.00, "status": "active"},
    "acc_1003": {"owner": "user_b", "currency": "USD", "balance": 3_400.00, "status": "active"},
    "acc_1004": {"owner": "user_a", "currency": "EUR", "balance": 800.00, "status": "active"},
}

# A small chance of a transient failure to let us exercise retry logic.
_TRANSIENT_FAILURE_TOOLS = {"check_account_balance", "transfer_funds", "send_payment"}
_TRANSIENT_CALL_COUNT: Dict[str, int] = {}


def _maybe_transient(tool_name: str) -> Optional[StructuredToolError]:
    """Inject a transient failure once per tool so retry logic can be tested."""
    if tool_name not in _TRANSIENT_FAILURE_TOOLS:
        return None
    _TRANSIENT_CALL_COUNT[tool_name] = _TRANSIENT_CALL_COUNT.get(tool_name, 0) + 1
    if _TRANSIENT_CALL_COUNT[tool_name] == 1:
        return transient_error(
            tool_name,
            "Upstream banking gateway temporarily unavailable.",
            retry_after=1.0,
        )
    return None



# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------


@dataclass
class Tool:
    """A single MCP-style tool with a JSON-schema input description."""

    name: str
    description: str
    input_schema: Dict[str, Any]
    handler: Callable[..., Dict[str, Any]]

    def to_mcp_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


class ToolRegistry:
    """Holds all registered tools and dispatches calls to their handlers."""

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def list_mcp(self) -> List[Dict[str, Any]]:
        return [t.to_mcp_dict() for t in self._tools.values()]

    def call(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        tool = self.get(name)
        if tool is None:
            raise KeyError(f"Unknown tool: {name}")
        return tool.handler(**arguments)


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------


def _require_active(account: Dict[str, Any], account_id: str) -> None:
    if account.get("status") != "active":
        raise validation_error(
            "check_account_balance",
            f"Account {account_id} is not active (status: {account.get('status')}).",
            account_id=account_id,
            status=account.get("status"),
        )


def check_account_balance_handler(account_id: str) -> Dict[str, Any]:
    """Return the current balance and currency for a single account."""
    err = _maybe_transient("check_account_balance")
    if err:
        raise err

    account = _ACCOUNTS.get(account_id)
    if account is None:
        raise validation_error(
            "check_account_balance",
            f"Account {account_id} does not exist.",
            account_id=account_id,
        )
    _require_active(account, account_id)

    return {
        "accountId": account_id,
        "owner": account["owner"],
        "currency": account["currency"],
        "balance": account["balance"],
        "status": account["status"],
    }



def transfer_funds_handler(
    from_account: str,
    to_account: str,
    amount: float,
    currency: str = "USD",
) -> Dict[str, Any]:
    """Move money between two accounts owned by the same user (internal)."""
    err = _maybe_transient("transfer_funds")
    if err:
        raise err

    if amount <= 0:
        raise validation_error(
            "transfer_funds",
            "Transfer amount must be greater than zero.",
            amount=amount,
        )

    src = _ACCOUNTS.get(from_account)
    dst = _ACCOUNTS.get(to_account)
    if src is None:
        raise validation_error(
            "transfer_funds",
            f"Source account {from_account} does not exist.",
            account_id=from_account,
        )
    if dst is None:
        raise validation_error(
            "transfer_funds",
            f"Destination account {to_account} does not exist.",
            account_id=to_account,
        )
    if src.get("owner") != dst.get("owner"):
        raise permission_error(
            "transfer_funds",
            "Internal transfers are only allowed between accounts owned by the same user.",
            from_account=from_account,
            to_account=to_account,
        )
    if src.get("currency") != currency or dst.get("currency") != currency:
        raise validation_error(
            "transfer_funds",
            f"Both accounts must be denominated in {currency}.",
            currency=currency,
        )
    if src.get("status") != "active" or dst.get("status") != "active":
        raise validation_error(
            "transfer_funds",
            "Both accounts must be active.",
            from_account_status=src.get("status"),
            to_account_status=dst.get("status"),
        )
    if src["balance"] < amount:
        raise validation_error(
            "transfer_funds",
            f"Insufficient funds: {from_account} has {src['balance']} {currency}, requested {amount}.",
            available=src["balance"],
            requested=amount,
        )

    src["balance"] -= amount
    dst["balance"] += amount
    return {
        "transferId": f"trx_{len(_ACCOUNTS)}_{from_account}_{to_account}",
        "fromAccount": from_account,
        "toAccount": to_account,
        "amount": amount,
        "currency": currency,
        "newSourceBalance": src["balance"],
        "newDestinationBalance": dst["balance"],
        "type": "internal_transfer",
    }



def send_payment_handler(
    payee: str,
    amount: float,
    currency: str = "USD",
    from_account: Optional[str] = None,
    reference: Optional[str] = None,
) -> Dict[str, Any]:
    """Send money to an external payee/third party (not an owned account)."""
    err = _maybe_transient("send_payment")
    if err:
        raise err

    if amount <= 0:
        raise validation_error(
            "send_payment",
            "Payment amount must be greater than zero.",
            amount=amount,
        )
    if not payee or not payee.strip():
        raise validation_error(
            "send_payment",
            "A payee name is required.",
        )

    # Default to the user's primary USD account when none is specified.
    if from_account is None:
        candidates = [aid for aid, a in _ACCOUNTS.items()
                      if a.get("owner") == "user_a" and a.get("currency") == currency and a.get("status") == "active"]
        if not candidates:
            raise permission_error(
                "send_payment",
                f"No active {currency} account available to fund the payment.",
            )
        from_account = candidates[0]

    src = _ACCOUNTS.get(from_account)
    if src is None:
        raise validation_error(
            "send_payment",
            f"Funding account {from_account} does not exist.",
            account_id=from_account,
        )
    if src.get("owner") != "user_a":
        raise permission_error(
            "send_payment",
            f"Account {from_account} is not owned by the current user.",
            account_id=from_account,
        )
    if src.get("currency") != currency:
        raise validation_error(
            "send_payment",
            f"Account {from_account} is denominated in {src.get('currency')}, not {currency}.",
            account_id=from_account,
            currency=src.get("currency"),
        )
    if src.get("status") != "active":
        raise validation_error(
            "send_payment",
            f"Account {from_account} is not active.",
            account_id=from_account,
        )
    if src["balance"] < amount:
        raise validation_error(
            "send_payment",
            f"Insufficient funds: {from_account} has {src['balance']} {currency}, requested {amount}.",
            available=src["balance"],
            requested=amount,
        )

    src["balance"] -= amount
    return {
        "paymentId": f"pmt_{len(_ACCOUNTS)}_{payee}",
        "payee": payee.strip(),
        "fromAccount": from_account,
        "amount": amount,
        "currency": currency,
        "newBalance": src["balance"],
        "reference": reference,
        "type": "external_payment",
    }


def block_account_handler(account_id: str, reason: str) -> Dict[str, Any]:
    """Freeze/block an account. Permission-sensitive - only staff may block."""
    account = _ACCOUNTS.get(account_id)
    if account is None:
        raise validation_error(
            "block_account",
            f"Account {account_id} does not exist.",
            account_id=account_id,
        )
    if account.get("status") == "blocked":
        return {
            "accountId": account_id,
            "status": "blocked",
            "message": "Account is already blocked.",
            "alreadyBlocked": True,
        }

    account["status"] = "blocked"
    return {
        "accountId": account_id,
        "status": "blocked",
        "reason": reason,
        "alreadyBlocked": False,
    }



# ---------------------------------------------------------------------------
# Tool definitions (MCP input schemas + descriptions)
# ---------------------------------------------------------------------------

CHECK_ACCOUNT_BALANCE_TOOL = Tool(
    name="check_account_balance",
    description=(
        "Retrieve the current balance, currency and status of a single bank account "
        "owned by the authenticated user. Use this when the user wants to know "
        "how much money is in a specific account, or to verify funds before a "
        "payment. Input: the accountId (string). Boundary conditions: returns a "
        "validation error if the account does not exist or is not active; may "
        "return a transient error if the banking gateway is temporarily unavailable."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "account_id": {
                "type": "string",
                "description": "Unique identifier of the account to query (e.g. 'acc_1001').",
            }
        },
        "required": ["account_id"],
        "additionalProperties": False,
    },
    handler=check_account_balance_handler,
)

# NOTE: transfer_funds and send_payment are similar (both move money). Their
# descriptions intentionally disambiguate: transfer_funds is INTERNAL between two
# accounts owned by the same user; send_payment is EXTERNAL to a third-party payee.
TRANSFER_FUNDS_TOOL = Tool(
    name="transfer_funds",
    description=(
        "Move money between two accounts that BOTH belong to the authenticated "
        "user (an INTERNAL transfer). Use this when the user wants to shift funds "
        "from one of their own accounts to another of their own accounts, e.g. "
        "'move $200 from savings to checking'. Both accounts must be active, owned "
        "by the same user, and denominated in the same currency. Inputs: "
        "fromAccount, toAccount, amount (must be > 0), currency. Boundary "
        "conditions: validation error for missing/unknown accounts, mismatched "
        "owners or currencies, inactive accounts, non-positive amount, or "
        "insufficient funds; transient error if the gateway is unavailable. "
        "Do NOT use this to pay a third party - use send_payment instead."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "from_account": {"type": "string", "description": "Source account ID (owned by user)."},
            "to_account": {"type": "string", "description": "Destination account ID (owned by user)."},
            "amount": {"type": "number", "description": "Amount to transfer, must be greater than 0."},
            "currency": {"type": "string", "description": "Currency code (default 'USD')."},
        },
        "required": ["from_account", "to_account", "amount"],
        "additionalProperties": False,
    },
    handler=transfer_funds_handler,
)



SEND_PAYMENT_TOOL = Tool(
    name="send_payment",
    description=(
        "Send money to an EXTERNAL payee / third party who is NOT one of the "
        "authenticated user's own accounts. Use this when the user wants to pay "
        "someone else, e.g. 'pay Acme Corp $150'. Inputs: payee (recipient name, "
        "required), amount (must be > 0), currency (default 'USD'), fromAccount "
        "(optional funding account; defaults to the user's primary active account "
        "in that currency), reference (optional). Boundary conditions: validation "
        "error for missing payee, unknown/inactive funding account, wrong currency, "
        "non-positive amount, or insufficient funds; permission error if no "
        "eligible funding account exists; transient error if the gateway is "
        "unavailable. Do NOT use this to move money between the user's own "
        "accounts - use transfer_funds instead."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "payee": {"type": "string", "description": "Name of the external recipient/payee."},
            "amount": {"type": "number", "description": "Amount to send, must be greater than 0."},
            "currency": {"type": "string", "description": "Currency code (default 'USD')."},
            "from_account": {"type": "string", "description": "Optional funding account ID."},
            "reference": {"type": "string", "description": "Optional payment reference/description."},
        },
        "required": ["payee", "amount"],
        "additionalProperties": False,
    },
    handler=send_payment_handler,
)

BLOCK_ACCOUNT_TOOL = Tool(
    name="block_account",
    description=(
        "Freeze/block a bank account so no further transactions can occur. This is "
        "a permission-sensitive administrative action. Use this only when the user "
        "explicitly requests an account be blocked and supplies a reason. Inputs: "
        "accountId (string), reason (string). Boundary conditions: validation "
        "error if the account does not exist; idempotent if already blocked."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "account_id": {"type": "string", "description": "Account ID to block."},
            "reason": {"type": "string", "description": "Reason for blocking the account."},
        },
        "required": ["account_id", "reason"],
        "additionalProperties": False,
    },
    handler=block_account_handler,
)

# ---------------------------------------------------------------------------
# Default registry
# ---------------------------------------------------------------------------

default_registry = ToolRegistry()
default_registry.register(CHECK_ACCOUNT_BALANCE_TOOL)
default_registry.register(TRANSFER_FUNDS_TOOL)
default_registry.register(SEND_PAYMENT_TOOL)
default_registry.register(BLOCK_ACCOUNT_TOOL)

__all__ = [
    "Tool",
    "ToolRegistry",
    "default_registry",
    "CHECK_ACCOUNT_BALANCE_TOOL",
    "TRANSFER_FUNDS_TOOL",
    "SEND_PAYMENT_TOOL",
    "BLOCK_ACCOUNT_TOOL",
    "check_account_balance_handler",
    "transfer_funds_handler",
    "send_payment_handler",
    "block_account_handler",
]

