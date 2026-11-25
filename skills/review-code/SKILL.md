---
name: review-code
description: Reviews code changes for logic errors, edge cases, dead code, and performance regressions. Use when the user asks for a review or asks about edge cases, dead code, or performance risks in recent changes.
---

# Review Code

## Trigger
Use when the user requests a review or asks about edge cases, dead code, or performance.

## Workflow
1. Confirm scope: branch, diff range, or files. If none is explicitly indicated, assume all changes since the most recent `main` or `origin/main` commit, whichever is later.
2. Read code and tests for the scoped changes.
3. List major assumptions and verify each against the code.
4. Analyze in order: logic and edge cases, performance, dead code.
5. Note missing tests or weak coverage that affects confidence.

## Output
- Findings ordered by severity: Blocker, Major, Minor.
- Each finding includes what, why it matters, and where in code.
- If no findings, state that explicitly and call out residual risks or test gaps.
