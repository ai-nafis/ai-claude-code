---
description: Show the current banking agent state (balances, status, recent transfers)
argument-hint: [account-id]
---

# /bank-status

Show the current state of the banking agent ledger.

Usage: `/bank-status` or `/bank-status acc_1001`

When an account-id is provided, print that account's balance, currency, and status.
When no account-id is provided, summarize all accounts in `multi_tool_agent/tools.py`
`_ACCOUNTS` and report any recent transfers/payments from the test history.

Steps:
1. Read `multi_tool_agent/tools.py` to inspect `_ACCOUNTS` and handler functions.
2. If an account-id argument was given, look it up and report its balance/currency/status.
3. Otherwise, list all accounts with their balances and statuses.
4. Mention the escalation threshold configured in `.claude/rules/api-conventions.yaml`.
