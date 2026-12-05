"""Data models for the multi-agent research pipeline.

Defines structured output separating content from metadata:
  * ``FindingMetadata`` - source attribution (URL, document name, date, credibility).
  * ``Finding`` - a single research finding (claim + evidence + metadata).
  * ``SubagentResult`` - outcome from one subagent invocation.
  * ``ErrorContext`` - structured error info for error propagation.
  * ``CoverageGap`` - a topic the pipeline could not fully cover.
  * ``ResearchReport`` - final synthesized report with provenance.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class FindingMetadata(BaseModel):
    """Source attribution for a finding."""

    source_url: Optional[str] = Field(
        None,
        description="URL of the source (for web sources).",
    )
    source_name: str = Field(..., description="Name of the source document or site.")
    publication_date: Optional[str] = Field(
        None,
        description="Publication date of the source, if known.",
    )
    retrieved_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        description="When the finding was retrieved.",
    )
    credibility_score: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Assessed credibility of the source (0.0-1.0).",
    )


class Finding(BaseModel):
    """A single research finding: content separated from metadata.

    ``claim`` is the substantive assertion; ``evidence_excerpt`` is the
    verbatim or paraphrased support; ``metadata`` carries provenance so the
    synthesis subagent can attribute every claim back to its source.
    """

    claim: str = Field(..., description="The substantive assertion.")
    evidence_excerpt: str = Field(
        ...,
        description="Evidence supporting the claim, quoted or paraphrased.",
    )
    metadata: FindingMetadata = Field(..., description="Source provenance.")


class SubagentResult(BaseModel):
    """Outcome of a single subagent invocation."""

    subagent_name: str = Field(..., description="Name of the subagent.")
    query: str = Field(..., description="The research query given to the subagent.")
    findings: List[Finding] = Field(
        default_factory=list,
        description="Findings returned by the subagent.",
    )
    success: bool = Field(
        default=True,
        description="Whether the subagent completed successfully.",
    )
    error_context: Optional["ErrorContext"] = Field(
        None,
        description="Structured error info if the subagent failed.",
    )
    execution_time_ms: float = Field(
        default=0.0,
        description="Time the subagent took to run.",
    )

    @property
    def source_count(self) -> int:
        return len({f.metadata.source_name for f in self.findings})


class ErrorContext(BaseModel):
    """Structured error context propagated when a subagent fails.

    Enables the coordinator to decide whether to retry, proceed with partial
    results, or surface a coverage gap.
    """

    failure_type: str = Field(
        ...,
        description="E.g. 'timeout', 'parse_error', 'rate_limit', 'no_results'.",
    )
    attempted_query: str = Field(..., description="The query that failed.")
    partial_results: List[Finding] = Field(
        default_factory=list,
        description="Any partial findings produced before failure.",
    )
    retryable: bool = Field(
        default=False,
        description="Whether retrying the same query is likely to help.",
    )
    message: str = Field(..., description="Human-readable error description.")


class CoverageGap(BaseModel):
    """A topic the pipeline could not fully cover."""

    topic: str = Field(..., description="The under-covered topic.")
    reason: str = Field(
        ...,
        description="Why coverage is incomplete (e.g. 'subagent timeout').",
    )
    attempted_queries: List[str] = Field(
        default_factory=list,
        description="Queries that were tried for this topic.",
    )


class ResearchReport(BaseModel):
    """Final synthesized research report with full provenance.

    Findings are split into ``established_findings`` (multiple sources agree)
    and ``contested_findings`` (sources disagree), so the reader can tell
    what is well-established versus what is disputed. Every claim carries its
    source attribution.
    """

    title: str = Field(..., description="Report title.")
    research_query: str = Field(..., description="The original research query.")
    established_findings: List[Finding] = Field(
        default_factory=list,
        description=(
            "Findings supported consistently across multiple independent sources."
        ),
    )
    contested_findings: List[Finding] = Field(
        default_factory=list,
        description=(
            "Findings where sources disagree; each carries its own attribution."
        ),
    )
    coverage_gaps: List[CoverageGap] = Field(
        default_factory=list,
        description="Topics the pipeline could not fully cover.",
    )
    sources: List[FindingMetadata] = Field(
        default_factory=list,
        description="All sources consulted, de-duplicated.",
    )
    summary: str = Field(..., description="Plain-language summary.")
    generated_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    )
    subagent_results: List[SubagentResult] = Field(
        default_factory=list,
        description="Raw results from each subagent, for audit.",
    )


# Allow forward references to resolve.
SubagentResult.model_rebuild()
ErrorContext.model_rebuild()
FindingMetadata.model_rebuild()
Finding.model_rebuild()
CoverageGap.model_rebuild()
ResearchReport.model_rebuild()

__all__ = [
    "FindingMetadata",
    "Finding",
    "SubagentResult",
    "ErrorContext",
    "CoverageGap",
    "ResearchReport",
]
