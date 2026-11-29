---
name: banking-agent-skill
description: Guidance for working with the multi_tool_agent banking agent codebase
context: fork
allowed-tools:
  - Read
  - Grep
  - glob
  - Edit
  - run_commands
---

# Banking Agent Skill

Project-scoped skill for the `multi_tool_agent` package. Use this skill when
editing the agentic loop, MCP-style tools, structured errors, or escalation
hook.

## Scope
This skill is active only within this repository fork. It does not pollute the
main conversation context outside the project.

## Key files
- `multi_tool_agent/tools.py` — MCP tool definitions and implementations
- `multi_tool_agent/agent.py` — agentic loop, models, simulated model
- `multi_tool_agent/errors.py` — StructuredToolError and helpers
- `multi_tool_agent/hooks.py` — EscalationHook
- `multi_tool_agent/test_agent.py` — pytest suite (13 tests)

## Conventions
- Follow `CLAUDE.md` (project root) and `.claude/rules/*`.
- Tool errors must use `StructuredToolError` with errorCategory/isRetryable.
- Tests run with `pytest`; no API key required (uses `SimulatedModel`).

## Allowed tools for this skill
Read, Grep, glob, Edit, run_commands only. No network, no writes outside the
repo, no destructive commands.
