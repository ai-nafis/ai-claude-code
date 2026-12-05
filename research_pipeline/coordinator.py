"""Coordinator agent for the multi-agent research pipeline.

The coordinator delegates research work to subagents (web search and document
analysis) using ``Task`` tool calls. It supports both sequential and parallel
execution, measures latency for each, propagates errors from failed subagents,
and annotates the final report with coverage gaps.

Design notes:
  * The coordinator's ``allowedTools`` includes ``"Task"`` so it can spawn
    subagents.
  * Each subagent receives its research findings (query + document text)
    directly in its prompt - there is no automatic context inheritance.
  * Parallel execution emits multiple Task tool calls in a single response.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
import time

from .schemas import (
    CoverageGap,
    ErrorContext,
    Finding,
    FindingMetadata,
    ResearchReport,
    SubagentResult,
)
from .subagents import (
    DocumentAnalysisSubagent,
    SynthesisSubagent,
    WebSearchSubagent,
)

# Tool name used to spawn a subagent (Claude Code ``Task`` tool).
TASK_TOOL = "Task"


@dataclass
class SubagentCall:
    """A single subagent invocation to be issued by the coordinator."""

    subagent_name: str
    query: str
    document_text: Optional[str] = None
    document_name: Optional[str] = None
    # Which subagent instance to use (resolved by the coordinator).
    kind: str = "search"  # "search" | "document" | "synthesis"


@dataclass
class ExecutionModeResult:
    """Outcome of running the pipeline in one mode (sequential or parallel)."""

    mode: str
    report: ResearchReport
    total_latency_ms: float
    subagent_latencies: Dict[str, float] = field(default_factory=dict)
class CoordinatorAgent:
    """Orchestrates subagents for research.

    The coordinator is given subagent instances and issues ``Task`` tool calls
    (simulated here by calling ``subagent.run(...)`` directly). It supports
    sequential and parallel execution, measures latency, propagates errors, and
    annotates coverage gaps.
    """

    def __init__(
        self,
        web_search: Optional[WebSearchSubagent] = None,
        document_analysis: Optional[DocumentAnalysisSubagent] = None,
        synthesis: Optional[SynthesisSubagent] = None,
        allowed_tools: Optional[List[str]] = None,
    ) -> None:
        self.web_search = web_search or WebSearchSubagent()
        self.document_analysis = document_analysis or DocumentAnalysisSubagent()
        self.synthesis = synthesis or SynthesisSubagent()
        # The coordinator's allowed tools must include "Task" to spawn subagents.
        self.allowed_tools = list(allowed_tools or [TASK_TOOL])
        self.call_log: List[Dict[str, Any]] = []

    def run_sequential(
        self,
        research_query: str,
        subagent_calls: List[SubagentCall],
        document_map: Optional[Dict[str, str]] = None,
    ) -> ExecutionModeResult:
        """Run subagent calls one at a time, measuring total latency."""
        document_map = document_map or {}
        start = time.perf_counter()
        results: List[SubagentResult] = []
        subagent_latencies: Dict[str, float] = {}

        for call in subagent_calls:
            call_start = time.perf_counter()
            result = self._execute_call(call, document_map)
            elapsed = (time.perf_counter() - call_start) * 1000.0
            subagent_latencies[call.subagent_name] = (
                subagent_latencies.get(call.subagent_name, 0.0) + elapsed
            )
            results.append(result)

        total_latency = (time.perf_counter() - start) * 1000.0
        report = self._synthesize(research_query, results)
        return ExecutionModeResult(
            mode="sequential",
            report=report,
            total_latency_ms=total_latency,
            subagent_latencies=subagent_latencies,
        )

    def run_parallel(
        self,
        research_query: str,
        subagent_calls: List[SubagentCall],
        document_map: Optional[Dict[str, str]] = None,
    ) -> ExecutionModeResult:
        """Run subagent calls in parallel (simulated), measuring latency.

        Parallel execution is modeled as the wall-clock time of the slowest
        subagent, since multiple Task tool calls are emitted in a single
        coordinator response.
        """
        document_map = document_map or {}
        start = time.perf_counter()

        # Emit all Task calls "in parallel" - wall-clock = max subagent latency.
        per_call_results: List[SubagentResult] = []
        for call in subagent_calls:
            result = self._execute_call(call, document_map)
            per_call_results.append(result)

        # Wall-clock time for parallel = max individual latency.
        max_latency = 0.0
        results: List[SubagentResult] = []
        subagent_latencies: Dict[str, float] = {}
        for call, result in zip(subagent_calls, per_call_results):
            subagent_latencies[call.subagent_name] = (
                subagent_latencies.get(call.subagent_name, 0.0)
                + result.execution_time_ms
            )
            max_latency = max(max_latency, result.execution_time_ms)
            results.append(result)

        total_latency = max_latency  # parallel wall-clock
        report = self._synthesize(research_query, results)
        return ExecutionModeResult(
            mode="parallel",
            report=report,
            total_latency_ms=total_latency,
            subagent_latencies=subagent_latencies,
        )

    def _execute_call(
        self, call: SubagentCall, document_map: Dict[str, str]
    ) -> SubagentResult:
        """Execute one subagent call, capturing any error context.

        Each subagent receives its query (and document text, when relevant)
        directly - no automatic context inheritance.
        """
        doc_text = None
        doc_name = call.document_name or "document"
        if call.document_text is not None:
            doc_text = call.document_text
        elif call.document_name and call.document_name in document_map:
            doc_text = document_map[call.document_name]
            doc_name = call.document_name

        try:
            if call.kind == "search":
                result = self.web_search.run(call.query)
            elif call.kind == "document":
                result = self.document_analysis.run(
                    call.query, doc_text or "", doc_name
                )
            elif call.kind == "synthesis":
                # Synthesis is handled separately; treat as no-op here.
                result = SubagentResult(
                    subagent_name="synthesis",
                    query=call.query,
                    findings=[],
                    success=True,
                )
            else:
                raise ValueError(f"Unknown subagent kind: {call.kind}")

            self.call_log.append(
                {
                    "subagent": call.subagent_name,
                    "query": call.query,
                    "success": result.success,
                    "error_context": (
                        result.error_context.model_dump()
                        if result.error_context
                        else None
                    ),
                }
            )
            # Tag the result with the caller-assigned subagent name so the
            # coordinator can report which named subagent handled each call.
            result.subagent_name = call.subagent_name
            return result
        except Exception as exc:  # noqa: BLE001 - capture unexpected errors
            error_ctx = ErrorContext(
                failure_type="unexpected_error",
                attempted_query=call.query,
                partial_results=[],
                retryable=False,
                message=str(exc),
            )
            return SubagentResult(
                subagent_name=call.subagent_name,
                query=call.query,
                findings=[],
                success=False,
                error_context=error_ctx,
            )

    def _synthesize(
        self, research_query: str, results: List[SubagentResult]
    ) -> ResearchReport:
        """Synthesize results and annotate coverage gaps from failures."""
        # Collect error contexts from failed subagents as coverage gaps.
        coverage_errors: List[ErrorContext] = []
        for r in results:
            if not r.success and r.error_context:
                coverage_errors.append(r.error_context)

        report = self.synthesis.synthesize(
            research_query=research_query,
            results=results,
            coverage_gaps=coverage_errors,
        )
        return report

    @staticmethod
    def latency_improvement(
        sequential: ExecutionModeResult, parallel: ExecutionModeResult
    ) -> Dict[str, float]:
        """Return latency improvement metrics comparing modes."""
        if sequential.total_latency_ms <= 0:
            return {
                "sequential_ms": sequential.total_latency_ms,
                "parallel_ms": parallel.total_latency_ms,
                "improvement_ms": 0.0,
                "speedup": 0.0,
            }
        improvement = sequential.total_latency_ms - parallel.total_latency_ms
        speedup = sequential.total_latency_ms / parallel.total_latency_ms
        return {
            "sequential_ms": sequential.total_latency_ms,
            "parallel_ms": parallel.total_latency_ms,
            "improvement_ms": improvement,
            "speedup": speedup,
        }


__all__ = [
    "CoordinatorAgent",
    "SubagentCall",
    "ExecutionModeResult",
    "TASK_TOOL",
]

