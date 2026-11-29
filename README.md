# ai-claude-code

Claude Certification Program exercises — Multi-Tool Agent with Escalation Logic
(Exercise 1) and Claude Code Team Development Workflow (Exercise 2).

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
└── multi_tool_agent/
    ├── __init__.py      Package exports
    ├── agent.py         Agentic loop, Model abstraction, SimulatedModel, AnthropicModel
    ├── errors.py        StructuredToolError (transient/validation/permission) + helpers
    ├── hooks.py         EscalationHook (before_tool_call interceptor)
    ├── tools.py         4 MCP-style tools + ToolRegistry + default ledger
    ├── test_agent.py    Pytest suite (13 tests)
    └── main.py          Demo script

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

## Run the demo

```bash
python3 -m multi_tool_agent.main
```

## Run the tests

```bash
/opt/anaconda3/bin/python -m pytest multi_tool_agent/test_agent.py -v
```
(Uses Python 3.13 with `pytest`; no Anthropic API key needed. 13 tests, all passing.)

## MCP servers

Project-level servers can be loaded with:
```bash
claude --mcp-config .mcp.json --print "..."
```
User-level personal server is configured in `~/.claude.json` and is active in
all Claude Code sessions.