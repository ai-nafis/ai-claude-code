# ai-claude-code — Project CLAUDE.md

Universal coding standards and testing conventions for all team members working
on this repository. These instructions apply to every Claude Code session
regardless of which file is being edited, and are intended to be consistent
across all developers.

## Project overview

This repository contains exercise solutions for the Claude Certification
Program. The primary package is `multi_tool_agent/`, a demonstration of an
agentic loop with MCP-style tool integration, structured error handling, and an
escalation hook (Exercise 1). Exercise 2 adds team-level Claude Code
configuration (this file, `.claude/rules/`, `.claude/skills/`, `.mcp.json`).

## Universal coding standards

### Language & version
- Python 3.11+ (target 3.11+ for compatibility; tests run on 3.13).
- Type annotations are required on all public functions and methods.

### Style
- Follow [PEP 8](https://pep8.org/) with 4-space indentation, double quotes for
  strings, and a 100-character line limit.
- Run the formatter/linter before committing (see Tooling below).

### Naming
- Modules/packages: `snake_case`
- Classes: `PascalCase`
- Functions/variables: `snake_case`
- Constants: `UPPER_SNAKE_CASE`
- Private members: single leading underscore `_private`

### Error handling
- Prefer explicit, structured errors over bare exceptions.
- Do not swallow exceptions without logging or re-raising.
- In `multi_tool_agent`, tool errors use `StructuredToolError` with
  `errorCategory` (`transient`/`validation`/`permission`) and `isRetryable`.

### Documentation
- Every public module, class, function, and method must have a docstring.
- Docstrings follow the numpydoc/Sphinx style: summary line, blank line, then
  `Parameters`, `Returns`, `Raises` sections as applicable.
- Keep README.md up to date when adding user-facing features.

### Imports
- Order: standard library, third-party, local/application.
- Use absolute imports (`from multi_tool_agent.x import y`).
- No wildcard imports (`from module import *`).

### Testing conventions
- Test framework: `pytest`.
- Test files live next to code as `test_<module>.py` (e.g. `multi_tool_agent/test_agent.py`).
- One test function per behavior; use descriptive names (`test_<what>_<condition>_<expectation>`).
- Use `@pytest.fixture` for shared setup/teardown (e.g. resetting mutable state).
- Tests must be deterministic and runnable without API keys or network access.
- Mock external services; never hit real APIs or databases in unit tests.
- Aim for high coverage of error paths (validation, permission, transient).

### Tooling
- Linter/formatter: `ruff` (if installed) — otherwise keep to PEP 8 manually.
- Tests: `python -m pytest` or `/opt/anaconda3/bin/python -m pytest`.
- Commit early and often; each commit should represent a single logical change.

### Git workflow
- Work on feature branches off `main`; never commit directly to `main`.
- Pull before pushing; resolve conflicts locally.
- Write clear commit messages: imperative mood, subject line ≤ 72 chars.

## How these instructions are applied

This `CLAUDE.md` sits at the project root and is loaded by Claude Code for every
session in this directory. All team members see the same standards, which keeps
the codebase consistent regardless of who is editing. Area-specific overrides
live in `.claude/rules/` (e.g. API vs testing conventions) and take precedence
for matching files.
