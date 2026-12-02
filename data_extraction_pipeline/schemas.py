"""JSON schema and Pydantic models for structured document extraction.

Defines DocumentExtraction, Citation, ExtractionError / ErrorType, and the
Anthropic-compatible extraction tool schema.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Literal

from pydantic import BaseModel, Field, model_validator


class Citation(BaseModel):
    """A single citation found in a document."""

    text: str = Field(..., description="The citation text exactly as it appears.")
    source_type: Literal["inline", "bibliography"] = Field(
        ...,
        description="Whether this citation appears inline or in a bibliography.",
    )
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence score for this citation (0.0-1.0).",
    )


class DocumentExtraction(BaseModel):
    """Structured data extracted from a source document.

    Required fields: title, authors, document_type, source_format,
    confidence_scores.  Optional / nullable fields: publication_date,
    document_type_detail, key_findings.  Nullable fields must be null when the
    information is absent - never fabricated.

    Enum-with-other pattern: document_type includes "other"; when selected,
    document_type_detail (a string) is required.
    """

    title: str = Field(..., description="Title of the document.")
    authors: List[str] = Field(..., description="List of author names.")
    publication_date: Optional[str] = Field(
        None,
        description="Publication date if present in the document, otherwise null.",
    )
    document_type: Literal[
        "research_paper", "report", "invoice", "contract", "other"
    ] = Field(
        ...,
        description=(
            "Type of document. Use 'other' only when none of the listed types "
            "apply, and populate document_type_detail in that case."
        ),
    )
    document_type_detail: Optional[str] = Field(
        None,
        description=(
            "Required when document_type is 'other'; free-text description of "
            "the actual type. Null otherwise."
        ),
    )
    key_findings: Optional[List[str]] = Field(
        None,
        description="Key findings or summary points, if any are present.",
    )
    source_format: Literal[
        "inline_citation", "bibliography", "narrative", "table", "mixed"
    ] = Field(
        ...,
        description=(
            "Structural format of the source document: inline citations, "
            "bibliography, narrative prose, structured tables, or mixed."
        ),
    )
    confidence_scores: Dict[str, float] = Field(
        ...,
        description=(
            "Field-level confidence scores (0.0-1.0) keyed by field name. "
            "Used to route low-confidence extractions to human review."
        ),
    )

    @model_validator(mode="after")
    def _require_detail_for_other(self) -> "DocumentExtraction":
        if self.document_type == "other" and not self.document_type_detail:
            raise ValueError(
                "document_type_detail is required when document_type is 'other'"
            )
        if self.document_type != "other" and self.document_type_detail is not None:
            raise ValueError(
                "document_type_detail should only be set when document_type is 'other'"
            )
        return self


# ---------------------------------------------------------------------------
# Validation error classification
# ---------------------------------------------------------------------------


class ErrorType:
    """Classification of validation errors for retry decisions."""

    FORMAT_MISMATCH = "format_mismatch"   # resolvable via retry (e.g. bad enum)
    INFORMATION_ABSENT = "information_absent"  # not resolvable (field not in source)


class ExtractionError(Exception):
    """A structured validation error with retry guidance."""

    def __init__(
        self,
        message: str,
        error_type: str,
        field: Optional[str] = None,
        failed_value: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_type = error_type
        self.field = field
        self.failed_value = failed_value
        self.is_retryable = error_type == ErrorType.FORMAT_MISMATCH

    def to_dict(self) -> Dict[str, Any]:
        return {
            "message": self.message,
            "error_type": self.error_type,
            "field": self.field,
            "failed_value": self.failed_value,
            "is_retryable": self.is_retryable,
        }


# ---------------------------------------------------------------------------
# Anthropic-compatible tool schema
# ---------------------------------------------------------------------------


def extraction_tool_schema() -> Dict[str, Any]:
    """Return the Anthropic tool input schema for document extraction.

    Generated from the Pydantic model so the two stay in sync.
    """
    json_schema = DocumentExtraction.model_json_schema()
    json_schema.pop("title", None)
    return {
        "name": "extract_document_data",
        "description": (
            "Extract structured data from a source document. Return null for any "
            "field that is not present in the document - do not fabricate values. "
            "When document_type is 'other', you must provide document_type_detail."
        ),
        "input_schema": json_schema,
    }

