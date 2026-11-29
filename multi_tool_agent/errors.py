"""Structured error responses for MCP-style tools.

Every tool error carries:
  * ``error_category``  - one of ``transient`` / ``validation`` / ``permission``
  * ``is_retryable``    - whether the agent should automatically retry
  * ``message``         - human-readable description for the user / agent
  * ``tool_name``       - which tool produced the error
  * ``retry_after``     - optional suggested delay in seconds (transient only)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


class ErrorCategory:
    """Canonical error categories mirroring the exercise requirements."""

    TRANSIENT = "transient"      # temporary failure (network, rate limit) -> retry
    VALIDATION = "validation"    # bad input / business rule violation -> explain to user
    PERMISSION = "permission"    # insufficient rights -> explain / escalate


@dataclass
class StructuredToolError(Exception):
    """A structured, machine- and human-readable tool error.

    Subclasses :class:`Exception` so it can be raised and caught directly by
    tool handlers and the agent loop.
    """

    error_category: str
    is_retryable: bool
    message: str
    tool_name: str
    retry_after: Optional[float] = None
    details: Optional[dict] = field(default=None, compare=False, repr=False)

    def __str__(self) -> str:
        return (
            f"[{self.tool_name}] {self.error_category} "
            f"(retryable={self.is_retryable}): {self.message}"
        )

    def to_dict(self) -> dict:
        """Serialize to a plain dict suitable for feeding back to the model."""
        payload: dict = {
            "error": True,
            "errorCategory": self.error_category,
            "isRetryable": self.is_retryable,
            "message": self.message,
            "tool": self.tool_name,
        }
        if self.retry_after is not None:
            payload["retryAfterSeconds"] = self.retry_after
        if self.details:
            payload["details"] = self.details
        return payload


def transient_error(tool_name: str, message: str, retry_after: Optional[float] = None, **details) -> StructuredToolError:
    return StructuredToolError(
        error_category=ErrorCategory.TRANSIENT,
        is_retryable=True,
        message=message,
        tool_name=tool_name,
        retry_after=retry_after,
        details=details or None,
    )


def validation_error(tool_name: str, message: str, **details) -> StructuredToolError:
    return StructuredToolError(
        error_category=ErrorCategory.VALIDATION,
        is_retryable=False,
        message=message,
        tool_name=tool_name,
        details=details or None,
    )


def permission_error(tool_name: str, message: str, **details) -> StructuredToolError:
    return StructuredToolError(
        error_category=ErrorCategory.PERMISSION,
        is_retryable=False,
        message=message,
        tool_name=tool_name,
        details=details or None,
    )
