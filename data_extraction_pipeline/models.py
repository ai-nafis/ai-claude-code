"""Model adapters for the extraction pipeline.

Provides SimulatedModel (offline, deterministic) and AnthropicModel (real API).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass
class ModelResponse:
    stop_reason: str
    content: List[Dict[str, Any]]
    raw: Any = None


Model = Callable[[List[Dict[str, Any]], List[Dict[str, Any]]], ModelResponse]


class SimulatedModel:
    """Deterministic model for offline testing.

    Scans the document for title/authors/date and emits a single
    extract_document_data tool_use block.  Fields it cannot find are omitted
    (the extractor nulls them out), verifying the model does not fabricate
    values for absent information.  Can inject a format error on the first call
    to exercise the validation-retry loop.
    """

    def __init__(self, inject_format_error_on: Optional[int] = None) -> None:
        self.inject_format_error_on = inject_format_error_on
        self.call_count = 0

    def __call__(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> ModelResponse:
        self.call_count += 1
        document_text = self._latest_document_text(messages)

        is_retry = self._is_retry_turn(messages)

        title = self._extract_field(document_text, r"title[:\s]+(.+)", default=None)
        authors_raw = self._extract_field(
            document_text, r"authors?[:\s]+(.+)", default=None
        )
        authors = [a.strip() for a in authors_raw.split(",")] if authors_raw else []
        date = self._extract_field(
            document_text, r"(?:date|published)[:\s]+(.+)", default=None
        )

        doc_type = "report"
        if "invoice" in document_text.lower():
            doc_type = "invoice"
        elif "contract" in document_text.lower():
            doc_type = "contract"
        elif "research" in document_text.lower() or "study" in document_text.lower():
            doc_type = "research_paper"

        source_format = "narrative"
        if "bibliography" in document_text.lower():
            source_format = "bibliography"
        elif "table" in document_text.lower():
            source_format = "table"

        confidence_scores: Dict[str, float] = {
            "title": 0.95 if title else 0.0,
            "authors": 0.9 if authors else 0.0,
            "document_type": 0.85,
            "source_format": 0.8,
            "confidence_scores": 0.9,
        }
        if date:
            confidence_scores["publication_date"] = 0.9
        else:
            confidence_scores["publication_date"] = 0.0

        if (
            self.inject_format_error_on is not None
            and self.call_count == self.inject_format_error_on
            and not is_retry
        ):
            tool_input: Dict[str, Any] = {
                "title": title or "Unknown",
                "authors": authors or ["Unknown"],
                "document_type": "not_a_real_type",
                "source_format": source_format,
                "confidence_scores": confidence_scores,
            }
            if date:
                tool_input["publication_date"] = date
            return ModelResponse(
                stop_reason="tool_use",
                content=[
                    {
                        "type": "tool_use",
                        "id": f"call_{self.call_count}",
                        "name": "extract_document_data",
                        "input": tool_input,
                    }
                ],
            )

        tool_input = {
            "title": title,
            "authors": authors,
            "document_type": doc_type,
            "source_format": source_format,
            "confidence_scores": confidence_scores,
        }
        if date:
            tool_input["publication_date"] = date

        # Drop None values so required fields aren't set to null (which Pydantic
        # rejects).  Absent optional fields are simply omitted.
        tool_input = {k: v for k, v in tool_input.items() if v is not None}

        if doc_type == "other":
            tool_input["document_type_detail"] = "uncategorized document"

        return ModelResponse(
            stop_reason="tool_use",
            content=[
                {
                    "type": "tool_use",
                    "id": f"call_{self.call_count}",
                    "name": "extract_document_data",
                    "input": tool_input,
                }
            ],
        )


    # -- helpers -------------------------------------------------------
    @staticmethod
    def _latest_document_text(messages: List[Dict[str, Any]]) -> str:
        for m in reversed(messages):
            if m.get("role") != "user":
                continue
            content = m.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = [
                    c.get("text", "")
                    for c in content
                    if isinstance(c, dict) and c.get("type") == "text"
                ]
                return "\n".join(parts)
        return ""

    @staticmethod
    def _extract_field(text: str, pattern: str, default: Any = None) -> Any:
        m = re.search(pattern, text, flags=re.I)
        return m.group(1).strip() if m else default

    @staticmethod
    def _is_retry_turn(messages: List[Dict[str, Any]]) -> bool:
        for m in messages:
            if m.get("role") != "user":
                continue
            content = m.get("content")
            if isinstance(content, str) and "failed validation" in content:
                return True
            if isinstance(content, list):
                for c in content:
                    if isinstance(c, dict) and "failed validation" in c.get("text", ""):
                        return True
        return False


class AnthropicModel:
    """Thin wrapper around the Anthropic Messages API."""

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
            content.append(
                {"type": block.type, **{k: v for k, v in block.model_dump().items() if k != "type"}}
            )

        return ModelResponse(
            stop_reason=response.stop_reason or "end_turn",
            content=content,
            raw=response,
        )

