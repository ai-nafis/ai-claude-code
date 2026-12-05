"""Tests for the multi-agent research pipeline (Exercise 4).

Covers delegation, parallel execution + latency, structured output /
attribution, error propagation with coverage gaps, and conflicting sources.
"""

from research_pipeline.coordinator import (
    CoordinatorAgent,
    ExecutionModeResult,
    SubagentCall,
    TASK_TOOL,
)
from research_pipeline.schemas import (
    CoverageGap,
    ErrorContext,
    Finding,
    FindingMetadata,
    ResearchReport,
)
from research_pipeline.subagents import (
    DocumentAnalysisSubagent,
    SynthesisSubagent,
    SubagentConfig,
    WebSearchSubagent,
)


def _make_coordinator(timeout_prob: float = 0.0) -> CoordinatorAgent:
    ws = WebSearchSubagent(
        SubagentConfig(name="web_search", timeout_probability=timeout_prob)
    )
    da = DocumentAnalysisSubagent(
        SubagentConfig(name="document_analysis", timeout_probability=0.0)
    )
    sy = SynthesisSubagent()
    return CoordinatorAgent(web_search=ws, document_analysis=da, synthesis=sy)
# ---------------------------------------------------------------------------
# Requirement 1: delegation + allowedTools + explicit prompt context
# ---------------------------------------------------------------------------

def test_coordinator_delegates_to_multiple_subagents():
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name="search_a", query="arctic ice", kind="search"),
        SubagentCall(
            subagent_name="doc_a",
            query="revenue",
            kind="document",
            document_text="Q3 revenue grew 12% year-over-year.",
            document_name="Q3 Strategy",
        ),
    ]
    result = coord.run_sequential("research", calls)
    subagents = {r.subagent_name for r in result.report.subagent_results}
    assert "search_a" in subagents
    assert "doc_a" in subagents


def test_allowed_tools_includes_task():
    coord = _make_coordinator()
    assert TASK_TOOL in coord.allowed_tools


def test_subagent_receives_findings_in_prompt():
    """The document subagent receives document text directly in its call."""
    coord = _make_coordinator()
    doc_text = "Q3 revenue grew 12% year-over-year driven by enterprise subscriptions."
    calls = [
        SubagentCall(
            subagent_name="doc_a",
            query="revenue",
            kind="document",
            document_text=doc_text,
            document_name="Q3 Strategy",
        )
    ]
    result = coord.run_sequential("revenue research", calls)
    assert result.report.subagent_results[0].success
    finding = result.report.subagent_results[0].findings[0]
    assert finding.metadata.source_name == "Q3 Strategy"
    assert "12%" in finding.claim

# ---------------------------------------------------------------------------
# Requirement 2: parallel execution + latency measurement
# ---------------------------------------------------------------------------

def test_parallel_latency_lower_than_sequential():
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name="s1", query="arctic ice", kind="search"),
        SubagentCall(subagent_name="s2", query="climate", kind="search"),
        SubagentCall(subagent_name="s3", query="sea ice", kind="search"),
    ]
    seq = coord.run_sequential("multi query", calls)
    par = coord.run_parallel("multi query", calls)
    assert par.total_latency_ms <= seq.total_latency_ms + 1.0
    metrics = CoordinatorAgent.latency_improvement(seq, par)
    assert metrics["improvement_ms"] >= 0
    assert metrics["speedup"] >= 1.0


def test_parallel_emits_multiple_task_calls_in_one_response():
    """Parallel mode should execute all subagent calls without waiting for each."""
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name=f"s{i}", query="arctic ice", kind="search")
        for i in range(4)
    ]
    par = coord.run_parallel("multi query", calls)
    assert len(par.report.subagent_results) == 4

# ---------------------------------------------------------------------------
# Requirement 3: structured output + attribution preserved
# ---------------------------------------------------------------------------

def test_finding_structure_has_claim_evidence_source_date():
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name="s1", query="arctic ice", kind="search"),
    ]
    result = coord.run_sequential("arctic ice", calls)
    findings = result.report.subagent_results[0].findings
    assert len(findings) > 0
    f = findings[0]
    assert f.claim
    assert f.evidence_excerpt
    assert f.metadata.source_name
    assert f.metadata.source_url or f.metadata.source_name
    assert f.metadata.publication_date is None or isinstance(
        f.metadata.publication_date, str
    )


def test_synthesis_preserves_source_attribution():
    """Every finding in the report keeps its source attribution."""
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name="s1", query="arctic ice", kind="search"),
        SubagentCall(subagent_name="s2", query="climate", kind="search"),
    ]
    result = coord.run_sequential("climate research", calls)
    for f in result.report.established_findings + result.report.contested_findings:
        assert f.metadata.source_name, "Every finding must carry a source name"
        assert f.claim, "Every finding must carry a claim"
    assert len(result.report.sources) > 0

# ---------------------------------------------------------------------------
# Requirement 4: error propagation + partial results + coverage gaps
# ---------------------------------------------------------------------------

def test_timeout_propagates_structured_error_context():
    coord = _make_coordinator(timeout_prob=1.0)
    calls = [
        SubagentCall(subagent_name="search_timeout", query="arctic ice", kind="search"),
    ]
    result = coord.run_sequential("arctic ice", calls)
    sr = result.report.subagent_results[0]
    assert sr.success is False
    assert sr.error_context is not None
    assert sr.error_context.failure_type == "timeout"
    assert sr.error_context.attempted_query == "arctic ice"
    assert sr.error_context.retryable is True


def test_coordinator_proceeds_with_partial_results():
    """When one subagent times out, the other still runs and results are kept."""
    coord = _make_coordinator(timeout_prob=1.0)
    calls = [
        SubagentCall(subagent_name="search_timeout", query="arctic ice", kind="search"),
        SubagentCall(
            subagent_name="doc_ok",
            query="revenue",
            kind="document",
            document_text="Q3 revenue grew 12% year-over-year.",
            document_name="Q3 Strategy",
        ),
    ]
    result = coord.run_sequential("mixed", calls)
    statuses = [r.success for r in result.report.subagent_results]
    assert False in statuses
    assert True in statuses
    assert len(result.report.contested_findings) + len(
        result.report.established_findings
    ) >= 1


def test_coverage_gap_annotated_for_failed_subagent():
    coord = _make_coordinator(timeout_prob=1.0)
    calls = [
        SubagentCall(subagent_name="search_timeout", query="arctic ice", kind="search"),
    ]
    result = coord.run_sequential("arctic ice", calls)
    assert len(result.report.coverage_gaps) == 1
    assert result.report.coverage_gaps[0].topic == "arctic ice"
    assert result.report.coverage_gaps[0].reason == "timeout"

# ---------------------------------------------------------------------------
# Requirement 5: conflicting source data preserved with attribution
# ---------------------------------------------------------------------------

def test_conflicting_sources_preserved_with_attribution():
    """Two sources with different claims -> both kept as contested with attribution."""
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name="s1", query="arctic ice", kind="search"),
    ]
    result = coord.run_sequential("arctic ice", calls)
    contested = result.report.contested_findings
    assert len(contested) >= 2
    sources_seen = {f.metadata.source_name for f in contested}
    assert len(sources_seen) >= 2
    for f in contested:
        assert f.metadata.source_name


def test_report_distinguishes_established_vs_contested():
    """The report has separate established_findings and contested_findings lists."""
    coord = _make_coordinator()
    calls = [
        SubagentCall(subagent_name="s1", query="arctic ice", kind="search"),
    ]
    result = coord.run_sequential("arctic ice", calls)
    report = result.report
    assert hasattr(report, "established_findings")
    assert hasattr(report, "contested_findings")
    all_claims = [f.claim for f in report.established_findings] + [
        f.claim for f in report.contested_findings
    ]
    assert len(all_claims) == len(set(all_claims))

