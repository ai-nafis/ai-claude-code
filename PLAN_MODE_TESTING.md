# Plan Mode vs Direct Execution — Testing Notes

This document records how to test Claude Code **plan mode** versus **direct
execution** on tasks of varying complexity, and when plan mode provides value.

## How to toggle modes

- **Direct execution (Act mode):** Claude Code runs tools immediately as it
  decides them. This is the default.
- **Plan mode:** Claude Code produces a plan first (a sequence of intended
  steps/tool calls) and waits for your approval before executing. Toggle with the
  `/plan` slash command or the plan/act switch in the UI.

## Test tasks

| # | Task | Complexity | Expected behavior |
|---|------|------------|-------------------|
| 1 | Single-file bug fix | Low | Direct execution is usually faster. Plan mode adds little value because there are few decision points and little risk. |
| 2 | Multifile library migration | Medium-High | Plan mode shines: it surfaces the full set of files to change, surfaces ripple effects, and lets you approve before edits spread across files. |
| 3 | New feature with multiple valid implementation approaches | High | Plan mode is most valuable here: it forces the model to compare approaches (e.g. add a new tool vs extend an existing one), surface trade-offs, and get buy-in before committing to one path. |

## How to run each test

```
# Direct execution (default)
claude -p "<task prompt>"

# Plan mode (approve-before-execute)
claude -p "<task prompt>"   # then use /plan in the session, or set plan mode
```

## What to observe

1. **Step count & tool calls:** Does plan mode reduce back-and-forth/tool churn?
2. **Surface of issues:** Does plan mode catch problems (e.g. wrong tool selection
   between `transfer_funds` and `send_payment`) before any state changes?
3. **Approval friction:** How many times did you have to approve/reject plan steps?
4. **Final quality:** Is the end result equivalent between modes?

## Expected findings (to fill in after running)

- **Task 1 (bug fix):** Direct execution likely preferred; plan mode overhead not justified.
- **Task 2 (migration):** Plan mode reduces risk of partial/inconsistent edits across files.
- **Task 3 (new feature):** Plan mode improves design quality by surfacing alternatives before implementation.

## Verification checklist

- [ ] Run task 1 in direct execution → note steps/time
- [ ] Run task 1 in plan mode → compare
- [ ] Run task 2 in direct execution → note issues
- [ ] Run task 2 in plan mode → note pre-execution issue detection
- [ ] Run task 3 in both modes → compare design quality
