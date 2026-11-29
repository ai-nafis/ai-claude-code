# ai-claude-code

Exercise 1: Build a Multi-Tool Agent with Escalation Logic
==========================================================

A Python implementation of an agentic loop with MCP-style tool integration,
structured error handling, and an escalation hook. No Anthropic API key is
required for the demo/tests — a deterministic `SimulatedModel` is used.

## Structure

```
multi_tool_agent/
  __init__.py      Package exports
  agent.py         Agentic loop, Model abstraction, SimulatedModel, AnthropicModel
  errors.py        StructuredToolError (transient/validation/permission) + helpers
  hooks.py         EscalationHook (before_tool_call interceptor)
  tools.py         4 MCP-style tools + ToolRegistry + default ledger
  test_agent.py    Pytest suite (13 tests)
  main.py          Demo script
```

## Requirements covered

1. **3-4 MCP tools with detailed descriptions** — `check_account_balance`,
   `transfer_funds`, `send_payment`, `block_account`. Each description covers
   purpose, expected inputs and boundary conditions.
   *Two similar tools:* `transfer_funds` (internal, between two of the user's
   own accounts) and `send_payment` (external, to a third-party payee) are
   deliberately alike; their descriptions disambiguate them to avoid selection
   confusion.

2. **Agentic loop with `stop_reason` handling** — The loop checks the model's
   `stop_reason`: `"tool_use"` triggers tool execution and feeds results back;
   `"end_turn"` presents the final response. Both are handled correctly
   (`agent.py:MultiToolAgent.run`).

3. **Structured error responses** — `StructuredToolError` carries
   `errorCategory` (`transient`/`validation`/`permission`), `isRetryable`, and a
   human-readable `message`. Transient errors are auto-retried; validation and
   permission errors are explained to the user (not retried).

4. **Escalation hook** — `EscalationHook.intercept` runs before each tool call
   and blocks money-moving operations above a configurable threshold, redirecting
   to an escalation workflow (returned as a structured tool result).

5. **Multi-concern messages** — The agent decomposes requests with multiple
   concerns, executes each tool, and synthesizes a unified response.

## Run the demo

```
python3 -m multi_tool_agent.main
```

## Run the tests

```
python3 -m pytest multi_tool_agent/test_agent.py -v
```
(Uses Python 3.13 with `pytest`; no Anthropic API key needed.)

