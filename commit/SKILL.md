---
name: commit
description: Package current changes into well-structured commits with changelog updates. Use when the user asks to "commit", "package changes", "create commits", "split commits", or wants to organize staged/unstaged changes into logical, dependency-ordered commits with conventional commit messages.
allowed-tools: Bash(git:*)
model: opus
---

# Commit

Package current changes into well-structured commits with changelog updates.

## Dependency Analysis (Do First)

Before staging anything, analyze the changes to understand dependencies:

1. **List all modified and untracked files** (`git status`, `git diff --stat`)
2. **Read each change** to understand what it does and what it references
3. **Map dependencies** - which changes reference or depend on others?
4. **Group logically** - changes that form a coherent unit go together
5. **Order by dependency** - commits should flow forward, never backward

### Dependency Ordering Principles

- Infrastructure before features (`.gitignore` for `.env` before scripts that use `.env`)
- Core functionality before consumers (script before the rule that references it)
- Independent changes can be ordered by logical progression
- Data/output comes last (e.g., generated files from using a new tool)

### Example Analysis

For a feature with: `.gitignore` changes, a new script, npm script addition, README docs, cursor rules, and generated data files:

```
.gitignore (enables .env)
    ↓
script + package.json + README (the feature, uses .env)
    ↓
cursor rules (reference the npm script)
    ↓
generated data (output of using the script)
```

### Handling Pre-commit Hook Failures

If the pre-commit hook fails on files you're not committing (e.g., lint errors in untracked files), use `--no-verify` for commits that don't include those files.

## Splitting Changes Within the Same File

When a single file contains changes belonging to different logical commits, do NOT lump them together. Use patch-based staging to split them.

**This applies to ALL files, including changelog files.** When preparing multiple commits, each commit's changelog entries must be staged separately - don't add all changelog updates in the first commit.

### Workflow

1. **Export the diff** for the file to a patch:
   ```bash
   git diff -- path/to/file > /tmp/stage.patch
   ```

2. **Edit the patch** to keep only hunks for the current commit. Either:
   - Delete entire hunks you don't want
   - If splitting within a hunk, update the line counts in the hunk header (`@@ -start,count +start,count @@`)

3. **Apply to index only:**
   ```bash
   git apply --cached /tmp/stage.patch
   ```

4. **Commit** the staged changes.

5. **Repeat** for remaining hunks in subsequent commits.

### When to Split

Split when a file contains:
- A bug fix AND a refactor
- Two unrelated features
- A behavioral change AND a cosmetic change
- Any changes that would make sense to revert or cherry-pick independently

### Example

A file has three hunks: (A) fixing a null check, (B) renaming a variable, (C) adding a new method.

- **Commit 1:** Apply patch with only hunk A - `fix: handle null case in parser`
- **Commit 2:** Apply patch with only hunk B - `refactor: rename ambiguous variable`
- **Commit 3:** Apply patch with only hunk C - `feat: add validation method`

Each commit is atomic and has a clear purpose. The git history remains useful for bisect and cherry-pick.

## Changelog and Knowledge Base Updates

Every commit must include:
1. **Changelog update (mandatory)** - covering all changes since the last changelog update
2. **Knowledge base update (if applicable)** - covering all learnings since the last knowledge-base update

These are tracked independently. Use git to find when each was last updated:
```bash
git log -1 --format="%H %ci" -- docs/changelog/
git log -1 --format="%H %ci" -- docs/knowledge-base/ docs/crm/
```

### Process

1. For each logical commit:
   - Stage the relevant file changes
   - **Changelog:** Review all commits since the last changelog update. Summarize what changed.
     - Update `/docs/changelog/index.md` with a one-line summary under today's date
     - Update `/docs/changelog/YYYY-MM-DD.md` with detailed notes
   - **Knowledge-base:** Review what you've learned since the last knowledge-base update.
     - Company info -> `/docs/knowledge-base/company.md`
     - People info -> `/docs/crm/<person>/<person>.md`
     - Process/style refinements -> appropriate file
   - Commit all together (changes + changelog + knowledge-base updates)

2. Repeat for each commit in the sequence.

### Changelog Format

**Index entry** (`/docs/changelog/index.md`):
- Add or update the summary line for today's date
- Keep it brief - one sentence covering what changed

**Detail entry** (`/docs/changelog/YYYY-MM-DD.md`):
- Add a subsection for each commit
- Include: what changed, why it matters, files affected
- Link to relevant CRM files when people are mentioned

### Example

If packaging 3 commits:

1. **Commit 1:** `docs: add parser context to context.md`
   - Files: `notes/context.md`, `docs/changelog/index.md`, `docs/changelog/2025-12-18.md`

2. **Commit 2:** `feat: create parser design note`
   - Files: `notes/parser.md`, `docs/changelog/index.md`, `docs/changelog/2025-12-18.md`

3. **Commit 3:** `docs: update Alex CRM with review ownership`
   - Files: `docs/crm/alex/alex.md`, `docs/changelog/index.md`, `docs/changelog/2025-12-18.md`

Each commit includes its own changelog update, not one big update at the end.

### What Counts as "New Information"

Update knowledge-base with anything learned since its last update that would be useful to remember:
- Facts about the company, products, or strategy
- Information about people (roles, relationships, feedback, context)
- Process discoveries or refinements
- Technical decisions or conventions

The scope is: everything since the last commit that touched knowledge-base files. This may span multiple work sessions. If there are no new learnings, changelog alone is sufficient.

## Commit Message Convention

Use conventional commits:
- `feat:` - new capability, memo, or significant addition
- `fix:` - corrections to broken behavior
- `refactor:` - improving existing code/rules without changing behavior
- `docs:` - documentation updates (README, changelog, inline docs)
- `chore:` - maintenance, setup, structure changes (gitignore, configs)

### Include the Why

Beyond describing what changed, commit messages should explain **why** the change was made. This context is invaluable for future git bisect or understanding decisions.

The "why" can live only in the commit message (doesn't need to be in the changelog), but should be present so someone reading git history understands the reasoning.

**Example:**

```
chore: remove review footers from all notes

Mentioning "reviews" in the footer could cause anxiety - sounds
evaluative rather than collaborative. The footer wasn't adding
value, so cut it entirely.
```

Not just:
```
chore: remove footers from notes
```
