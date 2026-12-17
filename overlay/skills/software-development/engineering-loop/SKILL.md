---
name: engineering-loop
description: Implement and verify a software task from one prompt, or resume a larger project from its handoff.
version: 1.0.0
---

# Engineering loop

1. Orient: confirm the working directory, read repository instructions, inspect `git status --short`, and find the project's actual test/build commands. Preserve existing changes.
2. Define done: turn the request into observable acceptance criteria. For a larger task, pick one independently verifiable slice at a time. Reuse an existing task or progress file; if none exists and the work spans sessions, keep a short `HERMES-PROGRESS.md` in the task workspace.
3. Baseline: run the most relevant existing check or reproduce the reported behavior. For UI work, start the app and reproduce the behavior in the browser when practical.
4. Implement the smallest complete change. Follow the [Ponytail](https://github.com/DietrichGebert/ponytail) principle: trace the affected callers, reuse an existing project pattern first, then reach for the standard library. Don't add a dependency or abstraction for a one-off. Keep validation, error handling, accessibility, and edge cases that the task needs. Add or update a regression test when appropriate. Keep independent agents on review/test design or on separate worktrees to avoid conflicting edits.
5. Verify: run the targeted check, then the appropriate build, broader tests and diff checks. For UI changes, exercise the affected path in the running browser; a successful HTTP response alone is not a UI test. For deployment tasks, distinguish local build, staging smoke, and an actual deployment.
6. If a check fails, use the actual error, make a focused correction and rerun. Stop when the checks pass, when the same blocker persists after two evidence-based retries, or when continuing needs a decision or access you do not have. Never change a valid acceptance check just to pass it.
7. Leave evidence: summarize files changed, checks and outcomes, and disclose material checks you skipped. For user-facing prose such as release notes or PR descriptions, use the bundled `humanizer` skill to edit style without changing facts or technical claims. Update the handoff for multi-session work with the next action and exact verification commands. Keep source-of-truth project state in the repo; write reusable, project-specific decisions and verified handoffs to Obsidian via `hermes-brain remember`.

On resume, read the handoff and current diff, then rerun the last relevant check before continuing. Stay within the requested task; a local build or smoke test does not imply authorization to publish or deploy.
