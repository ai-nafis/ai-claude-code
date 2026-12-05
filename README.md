# ai-claude-code

Claude Certification Program exercises — Multi-Tool Agent with Escalation Logic
(Exercise 1), Claude Code Team Development Workflow (Exercise 2), Structured
Data Extraction Pipeline (Exercise 3), and Multi-Agent Research Pipeline
(Exercise 4).

## Structure

```
ai-claude-code/
├── CLAUDE.md                      Project-level coding standards & testing conventions
├── PLAN_MODE_TESTING.md           Plan mode vs direct execution test plan (Exercise 2)
├── README.md                      This file
├── .mcp.json                      Project-level MCP server config (Exercise 2)
├── .claude/
│   ├── commands/
│   │   └── bank-status.md         Custom slash command (Exercise 2)
│   ├── rules/
│   │   ├── api-conventions.yaml   Path-specific rule: API code (Exercise 2)
│   │   └── testing-conventions.yaml Path-specific rule: test files (Exercise 2)
│   └── skills/
│       └── banking-agent-skill.md Project-scoped skill: context: fork + allowed-tools (Exercise 2)
├── data_extraction_pipeline/
│   ├── __init__.py      Package exports
│   ├── schemas.py         JSON schemas & Pydantic models for extraction (Exercise 3)
│   ├── models.py          SimulatedModel & AnthropicModel adapters (Exercise 3)
│   ├── extractor.py       Extraction engine with validation-retry loop (Exercise 3)
│   ├── fewshot.py         Few-shot examples for varied document formats (Exercise 3)
│   ├── batch.py           Batch processor with failure handling & SLA tracking (Exercise 3)
│   ├── review.py          Human review routing & accuracy analysis (Exercise 3)
│   └── test_pipeline.py   Pytest suite (13 tests) (Exercise 3)
├── multi_tool_agent/
│   ├── __init__.py      Package exports
│   ├── agent.py         Agentic loop, Model abstraction, SimulatedModel, AnthropicModel
│   ├── errors.py        StructuredToolError (transient/validation/permission) + helpers
│   ├── hooks.py         EscalationHook (before_tool_call interceptor)
│   ├── tools.py         4 MCP-style tools + ToolRegistry + default ledger
│   ├── test_agent.py    Pytest suite (13 tests)
│   └── main.py          Demo script
└── research_pipeline/
    ├── __init__.py      Package exports
    ├── schemas.py         Pydantic models for findings, reports, errors (Exercise 4)
    ├── subagents.py       Web search, document analysis, synthesis subagents (Exercise 4)
    ├── coordinator.py     Coordinator agent, sequential/parallel execution (Exercise 4)
    └── test_pipeline.py   Pytest suite (12 tests) (Exercise 4)

User-level config:
  ~/.claude.json   Personal experimental MCP server added (Exercise 2)
```

## Exercise 1 — Multi-Tool Agent with Escalation Logic

A Python implementation of an agentic loop with MCP-style tool integration,
structured error handling, and an escalation hook. No Anthropic API key is
required for the demo/tests — a deterministic `SimulatedModel` is used.

### Tools (4 MCP-style tools)
- `check_account_balance` — query a single account's balance/currency/status
- `transfer_funds` — INTERNAL transfer between two of the user's own accounts
- `send_payment` — EXTERNAL payment to a third-party payee
- `block_account` — freeze/block an account (permission-sensitive)

`transfer_funds` and `send_payment` are deliberately similar (both move money);
their descriptions disambiguate purpose, inputs, and boundary conditions to
avoid selection confusion.

### Agentic loop
- Inspects `stop_reason`: `tool_use` → execute tools and feed results back;
  `end_turn` → present the final synthesized response.
- Handles both correctly (`agent.py:MultiToolAgent.run`).

### Structured error responses
- `StructuredToolError` carries `errorCategory` (`transient`/`validation`/`permission`),
  `isRetryable`, and a human-readable `message`.
- Transient errors are auto-retried; validation/permission errors are explained
  to the user and not retried.

### Escalation hook
- `EscalationHook.intercept` runs before each tool call and blocks money-moving
  operations above a configurable threshold, redirecting to an escalation
  workflow (returned as a structured tool result).

### Multi-concern messages
- The agent decomposes requests with multiple concerns, executes each tool, and
  synthesizes a unified response.
## Exercise 2 — Claude Code Team Development Workflow

Team-level Claude Code configuration so standards are consistent across all
developers.

### 1. Project-level `CLAUDE.md`
Universal coding standards and testing conventions (PEP 8, typing, docstrings,
import ordering, git workflow, pytest conventions). Loaded by Claude Code for
every session in this directory, so all team members see the same instructions.

### 2. Path-specific rules (`.claude/rules/`)
YAML-frontmatter rules that load only when editing matching files:

| Rule file | `paths` glob | Applies to |
|-----------|-------------|------------|
| `api-conventions.yaml` | `multi_tool_agent/tools.py`, `multi_tool_agent/agent.py` | Agentic-loop core |
| `testing-conventions.yaml` | `**/test_*.py`, `**/*_test.py`, `**/*.test.*` | All test files |

### 3. Project-scoped skill (`.claude/skills/`)
`banking-agent-skill.md` with:
- `context: fork` — active only within this repository fork
- `allowed-tools` — `Read`, `Grep`, `glob`, `Edit`, `run_commands` only

Runs in isolation and does not pollute the main conversation context outside
the project.

### 4. MCP server configuration
- **Project-level** (`.mcp.json`): `project-banking-mock` and `project-filesystem`
  servers, with environment-variable expansion for credentials
  (`${BANKING_API_KEY}`, `${BANKING_API_BASE_URL}`, `${BANKING_TIMEOUT_MS:-5000}`).
- **User-level** (`~/.claude.json`): personal experimental
  `personal-experimental-fs` server with env-var expansion
  (`${EXPERIMENTAL_API_KEY}`, `${EXPERIMENTAL_BASE_URL:-http://localhost:9999}`).
- Both project- and user-level servers are available simultaneously.

### 5. Custom slash command (`.claude/commands/`)
`bank-status.md` — `/bank-status [account-id]` reports account balance/currency/status
from the banking agent ledger.

### 6. Plan mode vs direct execution
`PLAN_MODE_TESTING.md` documents how to test plan mode versus direct execution on
three task complexities:

| Task | Complexity | When plan mode adds value |
|------|-----------|---------------------------|
| Single-file bug fix | Low | Little — direct execution is faster |
| Multifile library migration | Medium-High | Surfaces ripple effects before edits spread |
| New feature with multiple valid approaches | High | Compares alternatives & gains buy-in before committing |
## Exercise 3 — Structured Data Extraction Pipeline

A Python implementation of a structured data extraction pipeline with JSON
schema design, tool_use for structured output, validation-retry loops, few-shot
prompting, batch processing, and human review routing. No Anthropic API key is
required for the demo/tests — a deterministic `SimulatedModel` is used.

### 1. Extraction tool with JSON schema
`extraction_tool_schema()` defines an Anthropic-compatible tool schema generated
from the Pydantic `DocumentExtraction` model:

- **Required fields:** `title`, `authors`, `document_type`, `source_format`,
  `confidence_scores`
- **Optional/nullable fields:** `publication_date`, `document_type_detail`,
  `key_findings` — the model returns `null` rather than fabricating values for
  absent information
- **Enum-with-other pattern:** `document_type` includes `"other"`; when
  selected, `document_type_detail` (a string) is required

### 2. Validation-retry loop
`DocumentExtractor.extract()` drives a tool_use-based extraction flow:
1. Call the model with the extraction tool schema + few-shot examples
2. Validate returned `extract_document_data` arguments against Pydantic
3. On validation failure, classify the error:
   - `format_mismatch` (retryable) — e.g. wrong enum, wrong type. A follow-up
     request is sent containing the document, the failed extraction, and the
     specific validation error.
   - `information_absent` (not retryable) — the field genuinely is not in the
     source; null is returned without retrying.

### 3. Few-shot examples
`FEW_SHOT_EXAMPLES` demonstrates extraction from documents with varied formats:
inline citations, bibliographies, narrative descriptions, structured tables,
missing fields, and the enum-with-other pattern. Prepended as conversation
messages to improve handling of structural variety.

### 4. Batch processing
`BatchProcessor.process_batch()` implements the Message Batches API pattern:
- Submits a batch of documents (supports 100+) with unique `custom_id` per job
- Chunks oversized documents before submission
- Handles failures by `custom_id`, resubmitting failed documents with
  modifications (e.g. further chunking)
- Calculates total processing time relative to SLA constraints

### 5. Human review routing
`ReviewRouter` outputs field-level confidence scores and routes low-confidence
extractions to human review:
- Fields below the confidence threshold are routed to human review
- Tracks accuracy by document type and field to verify consistent performance
- Provides `review_rate()` and `low_confidence_fields()` for analysis

## Exercise 4 — Multi-Agent Research Pipeline

A Python implementation of a multi-agent research pipeline with coordinator
delegation, parallel subagent execution, structured output with provenance
tracking, error propagation, and conflict-aware synthesis. No Anthropic API key
is required for the demo/tests — deterministic simulated subagents are used.

### 1. Coordinator agent with subagent delegation
`CoordinatorAgent` delegates research work to subagents (web search and document
analysis) via `Task` tool calls. The coordinator's `allowed_tools` includes
`"Task"`, and each subagent receives its research query (and document text,
when relevant) directly in its prompt — there is no automatic context
inheritance between subagents.

### 2. Parallel subagent execution + latency measurement
`run_parallel()` emits multiple `Task` tool calls in a single coordinator
response, modeled as wall-clock time of the slowest subagent. `run_sequential()`
executes calls one at a time. `latency_improvement()` compares the two modes
and reports speedup.

### 3. Structured output with provenance tracking
Each `Finding` separates content from metadata:
- `claim` — the substantive assertion
- `evidence_excerpt` — supporting evidence
- `metadata` — `FindingMetadata` with `source_url`, `source_name`,
  `publication_date`, `credibility_score`

The `SynthesisSubagent` preserves source attribution when combining findings
into `established_findings` (multi-source agreement) and
`contested_findings` (sources disagree).

### 4. Error propagation + coverage gaps
When a subagent times out or fails, `ErrorContext` is propagated with
`failure_type`, `attempted_query`, `partial_results`, `retryable`, and
`message`. The coordinator proceeds with partial results from other subagents
and annotates the final `ResearchReport` with `coverage_gaps` for unresolved
failures.

### 5. Conflicting source data
When two credible sources disagree (e.g., different statistics), the synthesis
output preserves both values with source attribution in
`contested_findings`, rather than arbitrarily selecting one. The report
distinguishes well-established findings from contested findings.

## Run the demo

```bash
python3 -m multi_tool_agent.main
```

## Run the tests

```bash
/opt/anaconda3/bin/python -m pytest multi_tool_agent/test_agent.py data_extraction_pipeline/test_pipeline.py research_pipeline/test_pipeline.py -v
```
(Uses Python 3.13 with `pytest`; no Anthropic API key needed. 38 tests, all passing.)

## MCP servers

Project-level servers can be loaded with:
```bash
claude --mcp-config .mcp.json --print "..."
```
User-level personal server is configured in `~/.claude.json` and is active in
all Claude Code sessions.
