---
name: clean-commit
description: Reimplement the current branch on a new branch with a clean, narrative-quality git commit history. Use when the user asks to "clean up commits", "rewrite history", "clean commit", "create a clean branch", or wants to restructure a branch's commit history for reviewer comprehension.
argument-hint: [new-branch-name]
allowed-tools: Bash(git:*), Bash(gh pr create:*)
model: opus
---

## Context

- Source branch: !`git branch --show-current`
- Git status: !`git status --short`
- Commits since main: !`git log main..HEAD --oneline`
- Full diff against main: !`git diff main...HEAD --stat`

## Task

Reimplement the current branch on a new branch with a clean, narrative-quality git commit history suitable for reviewer comprehension.

**New Branch Name**: Use `$ARGUMENTS` if provided, otherwise `{source_branch}-clean`.

### Steps

1. **Validate the source branch**
   - Ensure no uncommitted changes or merge conflicts
   - Confirm it is up to date with `main`

2. **Analyze the diff**
   - Study all changes between source branch and `main`
   - Form a clear understanding of the final intended state

3. **Create the clean branch**
   - Create a new branch off of `main` using the new branch name

4. **Plan the commit storyline**
   - Break the implementation into self-contained logical steps
   - Each step should reflect a stage of development—as if writing a tutorial

5. **Reimplement the work**
   - Recreate changes in the clean branch, committing step by step
   - Each commit must:
     - Introduce a single coherent idea
     - Include a clear commit message and description
   - **Use `git commit --no-verify` for all intermediate commits.** Pre-commit hooks check tests, types, and imports that may not pass until the full implementation is complete. Do not waste time fixing issues in intermediate commits that will be resolved by later commits.

6. **Verify correctness**
   - Confirm the final state exactly matches the source branch
   - Run the final commit **without** `--no-verify` to ensure all checks pass


### Rules

- The end state of the clean branch must be identical to the source branch, aside from the changelog and knowledge base update.
- Write commits in the style of "conventional commits".
