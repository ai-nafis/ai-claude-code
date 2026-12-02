"""Extraction engine with validation-retry loop.

The DocumentExtractor drives a tool_use-based extraction flow:
  1. Call the model with the extraction tool schema + few-shot examples.
  2. Validate returned extract_document_data args against Pydantic.
  3. On failure, classify as format_mismatch (retryable) or information_absent
     (not retryable). Retry format mismatches with a follow-up containing the
     document, failed extraction, and specific validation error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .schemas import (
    DocumentExtraction,
    ExtractionError,
    ErrorType,
    extraction_tool_schema,
)

MAX_RETRY_ATTEMPTS = 2
DEFAULT_REVIEW_THRESHOLD = 0.7


@dataclass
class ExtractionResult:
    """Outcome of extracting one document."""

    document_id: str
    extraction: Optional[DocumentExtraction]
    raw_tool_input: Optional[Dict[str, Any]]
    attempts: int
    retries: int
    errors: List[ExtractionError] = field(default_factory=list)
    resolved: bool = False
    routed_to_review: bool = False
    review_reason: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.extraction is not None and not self.routed_to_review

    def to_dict(self) -> Dict[str, Any]:
        return {
            "document_id": self.document_id,
            "success": self.success,
            "attempts": self.attempts,
            "retries": self.retries,
            "resolved": self.resolved,
            "routed_to_review": self.routed_to_review,
            "review_reason": self.review_reason,
            "errors": [e.to_dict() for e in self.errors],
            "extraction": (
                self.extraction.model_dump() if self.extraction else None
            ),
        }



class DocumentExtractor:
    """Extracts structured documents using tool_use with a validation-retry loop."""

    def __init__(
        self,
        model: Callable,
        tools: Optional[List[Dict[str, Any]]] = None,
        fewshot_messages: Optional[List[Dict[str, Any]]] = None,
        max_retries: int = MAX_RETRY_ATTEMPTS,
        review_threshold: float = DEFAULT_REVIEW_THRESHOLD,
    ) -> None:
        self.model = model
        self.tools = tools or [extraction_tool_schema()]
        self.fewshot_messages = fewshot_messages or []
        self.max_retries = max_retries
        self.review_threshold = review_threshold

    def extract(self, document_text: str, document_id: str) -> ExtractionResult:
        """Extract structured data from a single document."""
        result = ExtractionResult(
            document_id=document_id,
            extraction=None,
            raw_tool_input=None,
            attempts=0,
            retries=0,
        )

        messages: List[Dict[str, Any]] = list(self.fewshot_messages)
        messages.append(
            {
                "role": "user",
                "content": (
                    "Extract the structured data from the following document. "
                    "Return null for any field not present in the document - "
                    "do not fabricate values.\n\n---\n"
                    + document_text
                    + "\n---"
                ),
            }
        )

        last_tool_input: Optional[Dict[str, Any]] = None

        for attempt in range(1, self.max_retries + 2):
            result.attempts = attempt
            response = self.model(messages, self.tools)

            tool_use_blocks = [
                b for b in response.content if b.get("type") == "tool_use"
            ]
            if not tool_use_blocks:
                result.errors.append(
                    ExtractionError(
                        "Model did not invoke the extraction tool.",
                        ErrorType.INFORMATION_ABSENT,
                    )
                )
                break

            block = tool_use_blocks[0]
            last_tool_input = block.get("input", {}) or {}
            result.raw_tool_input = last_tool_input

            try:
                extraction = DocumentExtraction(**last_tool_input)
                result.extraction = extraction
                result.resolved = True
                self._route_review(result)
                return result
            except Exception as exc:
                err = self._classify_validation_error(exc, last_tool_input)
                result.errors.append(err)

                if err.is_retryable and attempt <= self.max_retries:
                    result.retries += 1
                    messages.append(
                        {
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "tool_use",
                                    "id": block.get("id", "retry"),
                                    "name": "extract_document_data",
                                    "input": last_tool_input,
                                }
                            ],
                        }
                    )
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "The previous extraction failed validation. "
                                "Validation error: "
                                + err.message
                                + ". Field: "
                                + str(err.field)
                                + ". Failed value: "
                                + str(err.failed_value)
                                + ".\n\nPlease re-extract from the document below, "
                                "correcting the format error. Return null for any "
                                "field not present in the document.\n\n---\n"
                                + document_text
                                + "\n---"
                            ),
                        }
                    )
                    continue
                break

        if last_tool_input is not None:
            partial = self._salvage_partial(last_tool_input, result.errors)
            if partial is not None:
                result.extraction = partial
                result.resolved = True
                self._route_review(result)
        return result

    @staticmethod
    def _classify_validation_error(
        exc: Exception, tool_input: Dict[str, Any]
    ) -> ExtractionError:
        """Classify a Pydantic validation error as retryable or not.

        Format mismatches (wrong enum, wrong type, missing required field that
        should be present) are retryable.  Information-absent errors (a nullable
        field the model tried to fill with a fabricated value) are not
        retryable - we instead null them out.
        """
        msg = str(exc)
        field = None
        failed_value = None

        errors_list = getattr(exc, "errors", None)
        if callable(errors_list):
            try:
                pydantic_errors = exc.errors()
                if pydantic_errors:
                    first = pydantic_errors[0]
                    field = ".".join(str(x) for x in first.get("loc", []))
                    failed_value = first.get("input")
                    msg = first.get("msg", msg)
                    etype = first.get("type", "")
                    if any(t in etype for t in ("enum", "literal_error", "missing")):
                        return ExtractionError(
                            msg, ErrorType.FORMAT_MISMATCH, field, failed_value
                        )
                    if "none_required" in etype or "null" in etype:
                        return ExtractionError(
                            msg, ErrorType.INFORMATION_ABSENT, field, failed_value
                        )
            except Exception:
                pass

        low = msg.lower()
        if any(w in low for w in ("enum", "literal", "missing field", "required")):
            return ExtractionError(msg, ErrorType.FORMAT_MISMATCH, field, failed_value)
        if any(w in low for w in ("none is not allowed", "null")):
            return ExtractionError(msg, ErrorType.INFORMATION_ABSENT, field, failed_value)

        return ExtractionError(msg, ErrorType.FORMAT_MISMATCH, field, failed_value)

    @staticmethod
    def _salvage_partial(
        tool_input: Dict[str, Any], errors: List[ExtractionError]
    ) -> Optional[DocumentExtraction]:
        """Build a partial DocumentExtraction with nulls for failed fields."""
        failed_fields = {e.field for e in errors if e.field}
        data = dict(tool_input)
        for f in failed_fields:
            if f in data:
                data[f] = None
        try:
            return DocumentExtraction(**data)
        except Exception:
            return None

    def _route_review(self, result: ExtractionResult) -> None:
        """Route extraction to human review if field confidence is low.

        Only fields with non-null values are checked - an absent field (null)
        should not trigger review just because its confidence was low.
        """
        if not result.extraction:
            return
        scores = result.extraction.confidence_scores or {}
        if not scores:
            return
        # Build a map of field -> value to check which fields are present.
        field_values = result.extraction.model_dump()
        relevant_scores = {
            f: c for f, c in scores.items()
            if field_values.get(f) is not None and f != "confidence_scores"
        }
        if not relevant_scores:
            return
        min_conf = min(relevant_scores.values())
        if min_conf < self.review_threshold:
            result.routed_to_review = True
            result.review_reason = (
                "Low field-level confidence ("
                f"{min_conf:.2f}"
                ") below threshold "
                f"{self.review_threshold}."
            )

