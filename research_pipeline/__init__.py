"""Multi-Agent Research Pipeline.

A demonstration of orchestrating subagents, managing context passing,
implementing error propagation, and handling synthesis with provenance
tracking (Exercise 4 of the Claude Certification Program).
"""
from .coordinator import CoordinatorAgent, ExecutionModeResult, SubagentCall, TASK_TOOL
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
    SubagentConfig,
)

__all__ = [
    "CoordinatorAgent",
    "ExecutionModeResult",
    "SubagentCall",
    "TASK_TOOL",
    "CoverageGap",
    "ErrorContext",
    "Finding",
    "FindingMetadata",
    "ResearchReport",
    "SubagentResult",
    "DocumentAnalysisSubagent",
    "SynthesisSubagent",
    "WebSearchSubagent",
    "SubagentConfig",
]
