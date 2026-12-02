"""Structured Data Extraction Pipeline.

A demonstration of JSON schema design, tool_use for structured output,
validation-retry loops, few-shot prompting, batch processing, and human
review routing (Exercise 3 of the Claude Certification Program).
"""
from .schemas import (
    DocumentExtraction,
    Citation,
    ExtractionError,
    ErrorType,
    extraction_tool_schema,
)
from .models import SimulatedModel, AnthropicModel, ModelResponse
from .extractor import ExtractionResult, DocumentExtractor
from .fewshot import FEW_SHOT_EXAMPLES
from .batch import BatchProcessor, BatchJob, BatchResult
from .review import ReviewRouter, ReviewDecision

__all__ = [
    "DocumentExtraction",
    "Citation",
    "ExtractionError",
    "ErrorType",
    "extraction_tool_schema",
    "SimulatedModel",
    "AnthropicModel",
    "ModelResponse",
    "ExtractionResult",
    "DocumentExtractor",
    "FEW_SHOT_EXAMPLES",
    "BatchProcessor",
    "BatchJob",
    "BatchResult",
    "ReviewRouter",
    "ReviewDecision",
]

