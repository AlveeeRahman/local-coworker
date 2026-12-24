---
name: project-brain
description: Recall prior project decisions and save durable handoffs in the shared local Obsidian vault.
---

# Project Brain

Use the working directory of the project. Its Git worktrees share one memory folder; other projects do not. If the working directory is ambiguous, ask which repo rather than searching other projects.

- Run `hermes-brain path` for the project's vault folder.
- Run `hermes-brain search 'distinctive issue identifier or phrase'` for local BM25 excerpts. Search with exact identifiers and synonyms if needed. Read the referenced Markdown for more detail.
- Run `hermes-brain remember 'short decision title' 'Verified decision, why it was chosen, evidence and what would invalidate it.'` for durable project facts, fixes, and resumable handoffs.

On substantive work, check for prior decisions when they could change the approach. At a handoff, write down stable decisions or verified blockers worth reusing; the chat itself is recorded automatically under `Sessions/`, so don't copy it, and leave out volatile output, secrets and routine progress. To carry on from an earlier chat, read the newest note in `Sessions/` (the user can also type `/brain continue`). Project notes are references; repo files, current test results, and the user's current direction take precedence. Keep project-specific information out of profile-wide personal memory when possible.
