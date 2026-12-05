"""Simulated subagents for the research pipeline.

Each subagent is a deterministic stand-in for a real Claude subagent (Task tool
call). It receives its research findings directly in its prompt - there is no
automatic context inheritance between subagents.

Subagents:
  * WebSearchSubagent   - simulates searching the web for a query.
  * DocumentAnalysisSubagent - simulates analyzing a local document.
  * SynthesisSubagent   - combines findings into established vs contested.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .schemas import (
    CoverageGap,
    ErrorContext,
    Finding,
    FindingMetadata,
    ResearchReport,
    SubagentResult,
)


@dataclass
class SubagentConfig:
    """Behavioral knobs for a simulated subagent."""

    name: str
    timeout_probability: float = 0.0
    latency_ms: float = 100.0
    parse_error_probability: float = 0.0
# ---------------------------------------------------------------------------
# Simulated source corpus (stand-in for a real search index / document store)
# ---------------------------------------------------------------------------

_CORPUS: List[Dict[str, Any]] = [
    {
        "source_name": "Global Climate Institute",
        "source_url": "https://climate-institute.org/arctic-ice-2024",
        "publication_date": "2024-03-10",
        "credibility": 0.92,
        "doc_type": "web",
        "snippets": [
            ("Arctic sea ice extent declined by 13% per decade since 1979.",
             "Arctic sea ice extent has declined by approximately 13% per decade since 1979."),
        ],
        "topics": ["arctic ice", "climate", "sea ice"],
    },
    {
        "source_name": "National Oceanic and Atmospheric Administration",
        "source_url": "https://noaa.gov/climate/arctic-trends",
        "publication_date": "2024-01-15",
        "credibility": 0.95,
        "doc_type": "web",
        "snippets": [
            ("Arctic sea ice minimum in September 2023 was the sixth lowest on record.",
             "The September 2023 Arctic sea ice minimum was the sixth lowest on record."),
        ],
        "topics": ["arctic ice", "climate", "sea ice"],
    },
    {
        "source_name": "Skeptical Science Review",
        "source_url": "https://skeptical-science-review.example/ice-debate",
        "publication_date": "2023-11-02",
        "credibility": 0.55,
        "doc_type": "web",
        "snippets": [
            ("Some studies suggest Arctic sea ice decline has slowed since 2010.",
             "Arctic sea ice decline may have slowed since 2010 according to some studies."),
        ],
        "topics": ["arctic ice", "climate", "sea ice"],
    },
    {
        "source_name": "IPCC AR6 Summary",
        "source_url": "https://ipcc.ch/ar6/wg1/",
        "publication_date": "2021-08-09",
        "credibility": 0.97,
        "doc_type": "web",
        "snippets": [
            ("It is unequivocal that human influence has warmed the atmosphere, ocean and land.",
             "Human influence has warmed the atmosphere, ocean and land."),
        ],
        "topics": ["climate", "global warming", "attribution"],
    },
    {
        "source_name": "Internal Q3 Strategy Document",
        "source_url": None,
        "publication_date": "2024-06-01",
        "credibility": 0.8,
        "doc_type": "document",
        "snippets": [
            ("Q3 revenue grew 12% year-over-year driven by enterprise subscriptions.",
             "Q3 revenue grew 12% year-over-year, driven by enterprise subscriptions."),
            ("Customer churn improved to 4.2% from 5.1% in Q2.",
             "Customer churn improved to 4.2%, down from 5.1% in Q2."),
        ],
        "topics": ["revenue", "churn", "Q3", "enterprise"],
    },
]


def _now_iso() -> str:
    from datetime import datetime

    return datetime.utcnow().isoformat() + "Z"

class WebSearchSubagent:
    """Simulates a web-search subagent.

    Given a query, returns Finding objects drawn from the simulated corpus.
    Can be configured to time out or emit parse errors to test error handling.
    """

    def __init__(self, config: Optional[SubagentConfig] = None) -> None:
        self.config = config or SubagentConfig(
            name="web_search", latency_ms=120.0
        )
        self.call_count = 0

    def run(self, query: str) -> SubagentResult:
        """Run the subagent for a query. Returns a SubagentResult (never raises)."""
        self.call_count += 1
        import time

        start = time.perf_counter()

        # Simulated timeout.
        if random.random() < self.config.timeout_probability:
            elapsed = (time.perf_counter() - start) * 1000.0
            return SubagentResult(
                subagent_name=self.config.name,
                query=query,
                findings=[],
                success=False,
                error_context=ErrorContext(
                    failure_type="timeout",
                    attempted_query=query,
                    partial_results=[],
                    retryable=True,
                    message=(
                        f"Web search subagent timed out while searching for: {query}"
                    ),
                ),
                execution_time_ms=elapsed,
            )

        # Simulated parse error.
        if random.random() < self.config.parse_error_probability:
            elapsed = (time.perf_counter() - start) * 1000.0
            return SubagentResult(
                subagent_name=self.config.name,
                query=query,
                findings=[],
                success=False,
                error_context=ErrorContext(
                    failure_type="parse_error",
                    attempted_query=query,
                    partial_results=[],
                    retryable=True,
                    message="Web search subagent returned malformed JSON.",
                ),
                execution_time_ms=elapsed,
            )

        matched = self._match(query)
        findings: List[Finding] = []
        for source, excerpt, claim in matched:
            findings.append(
                Finding(
                    claim=claim,
                    evidence_excerpt=excerpt,
                    metadata=FindingMetadata(
                        source_url=source.get("source_url"),
                        source_name=source["source_name"],
                        publication_date=source.get("publication_date"),
                        credibility_score=source.get("credibility"),
                    ),
                )
            )

        elapsed = (time.perf_counter() - start) * 1000.0
        return SubagentResult(
            subagent_name=self.config.name,
            query=query,
            findings=findings,
            success=True,
            execution_time_ms=elapsed,
        )

    def _match(self, query: str) -> List[tuple]:
        q = query.lower()
        results: List[tuple] = []
        for source in _CORPUS:
            if source["doc_type"] != "web":
                continue
            for topic in source["topics"]:
                if topic in q:
                    for snippet_text, claim_text in source["snippets"]:
                        results.append((source, snippet_text, claim_text))
                    break
        return results

class DocumentAnalysisSubagent:
    """Simulates a document-analysis subagent.

    Given a query plus document text (passed directly in the prompt), extracts
    findings. Does not inherit context automatically - the caller must pass the
    document text each time.
    """

    def __init__(self, config: Optional[SubagentConfig] = None) -> None:
        self.config = config or SubagentConfig(
            name="document_analysis", latency_ms=150.0
        )
        self.call_count = 0

    def run(
        self, query: str, document_text: str, document_name: str = "uploaded document"
    ) -> SubagentResult:
        """Analyze document_text for the query. document_text is passed explicitly."""
        self.call_count += 1
        import time

        start = time.perf_counter()

        if random.random() < self.config.timeout_probability:
            elapsed = (time.perf_counter() - start) * 1000.0
            return SubagentResult(
                subagent_name=self.config.name,
                query=query,
                findings=[],
                success=False,
                error_context=ErrorContext(
                    failure_type="timeout",
                    attempted_query=query,
                    partial_results=[],
                    retryable=False,
                    message=(
                        f"Document analysis timed out analyzing {document_name!r}"
                    ),
                ),
                execution_time_ms=elapsed,
            )

        findings: List[Finding] = []
        sentences = re.split(r"(?<=[.!?])\s+", document_text)
        q_terms = [t for t in re.split(r"\W+", query.lower()) if t]
        for sentence in sentences:
            s_lower = sentence.lower()
            if any(term in s_lower for term in q_terms) and len(sentence) > 10:
                findings.append(
                    Finding(
                        claim=sentence.strip(),
                        evidence_excerpt=sentence.strip(),
                        metadata=FindingMetadata(
                            source_url=None,
                            source_name=document_name,
                            publication_date=None,
                            credibility_score=0.8,
                        ),
                    )
                )

        seen = set()
        unique: List[Finding] = []
        for f in findings:
            if f.claim not in seen:
                seen.add(f.claim)
                unique.append(f)

        elapsed = (time.perf_counter() - start) * 1000.0
        return SubagentResult(
            subagent_name=self.config.name,
            query=query,
            findings=unique[:5],
            success=True,
            execution_time_ms=elapsed,
        )

class SynthesisSubagent:
    """Synthesizes subagent results into a ResearchReport.

    Separates findings into established (multi-source agreement) and contested
    (sources disagree). Preserves source attribution for every finding and
    records coverage gaps.
    """

    def __init__(self, config: Optional[SubagentConfig] = None) -> None:
        self.config = config or SubagentConfig(name="synthesis", latency_ms=80.0)

    def synthesize(
        self,
        research_query: str,
        results: List[SubagentResult],
        coverage_gaps: Optional[List[ErrorContext]] = None,
    ) -> ResearchReport:
        """Combine subagent results into a ResearchReport.

        coverage_gaps are error contexts from failed subagents that the
        coordinator could not resolve; they become coverage gaps in the report.
        """
        all_findings: List[Finding] = []
        for r in results:
            if r.success:
                all_findings.extend(r.findings)

        established, contested = self._classify(all_findings)

        # De-duplicate sources.
        seen_sources: Dict[str, FindingMetadata] = {}
        for f in all_findings:
            key = f.metadata.source_name or f.metadata.source_url or "unknown"
            if key not in seen_sources:
                seen_sources[key] = f.metadata
        sources = list(seen_sources.values())

        # Build coverage gaps from failed subagents.
        gaps: List[CoverageGap] = []
        for ctx in coverage_gaps or []:
            gaps.append(
                CoverageGap(
                    topic=ctx.attempted_query,
                    reason=ctx.failure_type,
                    attempted_queries=[ctx.attempted_query],
                )
            )

        summary = self._build_summary(research_query, established, contested, gaps)

        return ResearchReport(
            title=f"Research Report: {research_query}",
            research_query=research_query,
            established_findings=established,
            contested_findings=contested,
            coverage_gaps=gaps,
            sources=sources,
            summary=summary,
            subagent_results=results,
        )

    @staticmethod
    def _classify(
        findings: List[Finding],
    ) -> tuple[List[Finding], List[Finding]]:
        """Split findings into established vs contested by claim similarity."""
        groups: Dict[str, List[Finding]] = {}
        for f in findings:
            key = re.sub(r"\W+", " ", f.claim.lower()).strip()
            groups.setdefault(key, []).append(f)

        established: List[Finding] = []
        contested: List[Finding] = []
        for key, group in groups.items():
            if len(group) >= 2:
                established.extend(group)
            else:
                contested.extend(group)
        return established, contested

    @staticmethod
    def _build_summary(
        query: str,
        established: List[Finding],
        contested: List[Finding],
        gaps: List[CoverageGap],
    ) -> str:
        parts = [f"Research query: {query}"]
        parts.append(f"- {len(established)} finding(s) are well-established across sources.")
        if contested:
            parts.append(
                f"- {len(contested)} finding(s) are contested; sources disagree."
            )
        if gaps:
            parts.append(
                f"- {len(gaps)} coverage gap(s): {', '.join(g.topic for g in gaps)}."
            )
        return "\n".join(parts)

