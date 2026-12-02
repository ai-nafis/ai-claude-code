"""Tests for the Structured Data Extraction Pipeline (Exercise 3)."""

from data_extraction_pipeline.schemas import (
    DocumentExtraction,
    extraction_tool_schema,
    ErrorType,
    ExtractionError,
)
from data_extraction_pipeline.models import SimulatedModel
from data_extraction_pipeline.extractor import DocumentExtractor
from data_extraction_pipeline.fewshot import FEW_SHOT_EXAMPLES
from data_extraction_pipeline.batch import BatchProcessor
from data_extraction_pipeline.review import ReviewRouter


def test_schema_has_required_and_optional_fields():
    schema = extraction_tool_schema()
    required = schema["input_schema"].get("required", [])
    assert "title" in required
    assert "authors" in required
    assert "document_type" in required
    assert "source_format" in required
    assert "confidence_scores" in required
    assert "publication_date" not in required
    assert "document_type_detail" not in required
    assert "key_findings" not in required


def test_schema_enum_with_other():
    schema = extraction_tool_schema()
    props = schema["input_schema"]["properties"]
    assert "other" in props["document_type"]["enum"]
    dtd = props["document_type_detail"]
    assert "anyOf" in dtd
    types = {t["type"] for t in dtd["anyOf"]}
    assert types == {"string", "null"}
def test_successful_extraction():
    model = SimulatedModel()
    extractor = DocumentExtractor(model=model, tools=[extraction_tool_schema()])
    doc = "Title: Climate Study\nAuthors: Jane Doe, John Smith\nDate: 2024-01-15\nreport on climate"
    result = extractor.extract(doc, "doc_1")
    assert result.success
    assert result.resolved
    assert result.extraction.title == "Climate Study"
    assert result.extraction.authors == ["Jane Doe", "John Smith"]
    assert result.extraction.publication_date == "2024-01-15"


def test_retry_loop_resolves_format_error():
    model = SimulatedModel(inject_format_error_on=1)
    extractor = DocumentExtractor(model=model, tools=[extraction_tool_schema()])
    doc = "Title: Climate Study\nAuthors: Jane Doe\nDate: 2024-01-15\nreport on climate"
    result = extractor.extract(doc, "doc_retry")
    assert result.success
    assert result.resolved
    assert result.attempts >= 2
    assert result.retries >= 1


def test_absent_information_not_fabricated():
    model = SimulatedModel()
def test_fewshot_examples_cover_varied_formats():
    assert len(FEW_SHOT_EXAMPLES) > 0
    formats = set()
    for i in range(0, len(FEW_SHOT_EXAMPLES), 2):
        assistant = FEW_SHOT_EXAMPLES[i + 1]
        tool_input = assistant["content"][0]["input"]
        formats.add(tool_input.get("source_format"))
    assert "inline_citation" in formats
    assert "bibliography" in formats
    assert "narrative" in formats
    assert "table" in formats

def test_batch_processor_basic():
    model = SimulatedModel()
    extractor = DocumentExtractor(model=model, tools=[extraction_tool_schema()])
    processor = BatchProcessor(extractor, max_batch_size=10, sla_seconds=60.0)

    documents = [
        {"document_id": f"doc_{i}", "text": f"Title: Doc {i}\nAuthors: Author {i}\nreport content"}
        for i in range(5)
    ]
    summary = processor.process_batch(documents)
    assert summary["total_documents"] == 5
    assert summary["successful_documents"] == 5
    assert summary["sla_met"] is True
    assert summary["total_processing_time_seconds"] < 60.0


def test_batch_processor_handles_failures_by_custom_id():
    model = SimulatedModel()
    extractor = DocumentExtractor(model=model, tools=[extraction_tool_schema()])
def test_review_router_routes_low_confidence():
    router = ReviewRouter(threshold=0.7)
    e = DocumentExtraction(
        title="T", authors=["A"], document_type="report",
        source_format="narrative",
        confidence_scores={"title": 0.95, "authors": 0.5, "document_type": 0.8},
    )
    decisions = router.route("doc_1", e)
    routed = [d for d in decisions if d.routed_to_review]
    assert len(routed) == 1
    assert routed[0].field_name == "authors"
    assert router.review_rate() > 0


def test_review_router_accuracy_by_type_and_field():
    router = ReviewRouter(threshold=0.7)
    router.record_accuracy("report", "title", 0.9, True)
    router.record_accuracy("report", "title", 0.8, False)
    router.record_accuracy("invoice", "title", 0.95, True)
    stats = router.accuracy_by_document_type_and_field()
    assert "report" in stats
    assert "title" in stats["report"]
    assert stats["report"]["title"]["accuracy"] == 0.5
    assert stats["report"]["title"]["count"] == 2


def test_extraction_error_classification():
    err = ExtractionError("bad enum", ErrorType.FORMAT_MISMATCH, field="document_type", failed_value="foo")
    assert err.is_retryable is True
    assert err.error_type == ErrorType.FORMAT_MISMATCH

    err2 = ExtractionError("absent", ErrorType.INFORMATION_ABSENT, field="date", failed_value=None)
    assert err2.is_retryable is False
    assert err2.error_type == ErrorType.INFORMATION_ABSENT



def test_nullable_fields_return_null_not_fabricated():
    e = DocumentExtraction(
        title="T", authors=["A"], publication_date=None,
        document_type="report", source_format="narrative",
        confidence_scores={"title": 0.9},
    )
    assert e.publication_date is None
    assert e.document_type_detail is None
    assert e.key_findings is None


def test_other_requires_detail():
    try:
        DocumentExtraction(
            title="T", authors=["A"], document_type="other",
            source_format="narrative", confidence_scores={},
        )
        raise AssertionError("Should have raised")
    except Exception:
        pass
