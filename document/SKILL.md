---
name: document
description: Add comprehensive documentation for the current branch's changes including changelog and knowledge-base entries. Use when the user asks to "document changes", "write changelog", "document branch", "update documentation", or wants to capture what changed on a branch and why.
allowed-tools: Bash(git:*)
model: opus
---

## Context

- Source branch: !`git branch --show-current`
- Git status: !`git status --short`
- Commits since main: !`git log main..HEAD --oneline`
- Full diff against main: !`git diff main...HEAD --stat`

## Task

Write and commit documentation clearly explaining the full scope of the current branch's changes.

### Steps

1. **Validate the source branch**
   - Ensure no uncommitted changes or merge conflicts
   - Confirm it is up to date with `main`

2. **Analyze the diff**
   - Run `git diff main...HEAD` to study the **net diff** between the branch and `main`
   - Form a clear understanding of the final intended state
   - IMPORTANT: Document the net result of changes, NOT a commit-by-commit narrative. The diff against main is the only thing that matters — intermediate implementation steps, refactors, or fixups within the branch are irrelevant.

3. **Write documentation**
    - Write changelog and knowledge-base entries covering the full scope of the current branch's changes.

### Rules

#### Changelog Format

**Index entry** (`/docs/changelog/index.md`):
- Add or update the summary line for today's date
- Keep it brief - one sentence covering what changed

**Detail entry** (`/docs/changelog/YYYY-MM-DD.md`):
- Add a detailed subsection representing this entire branch.
- Describe features and changes as they exist in the final state, not how they were built.
- Focus on what changed, why it matters, and key design decisions — not implementation minutiae like ref names, effect sequencing, or internal variable plumbing.

#### What Counts as "New Information"

Update knowledge-base with anything learned since its last update that would be useful to remember:
- Facts about the company, products, or strategy
- Process discoveries or refinements
- Technical decisions or conventions

The scope is: everything since the last commit that touched knowledge-base files. This may span multiple work sessions. If there are no new learnings, changelog alone is sufficient.
