---
name: clean-commit
description: Reimplement the current branch on a new branch with a clean, narrative-quality git commit history. Use when the user asks to "clean up commits", "rewrite history", "clean commit", "create a clean branch", or wants to restructure a branch's commit history for reviewer comprehension.
argument-hint: [new-branch-name]
---

Reimplement the current branch on a new branch with a clean, narrative-quality git commit history suitable for reviewer comprehension.

**Who does the work.** If this file was handed to you as a subagent's task, you do it: follow the procedure below and delegate nothing. Otherwise, when your harness has a `clean-commit` agent, dispatch exactly one and relay its report; when it has subagents but no agent by that name, hand this whole file to one fresh subagent. Only when there are no subagents at all, follow the procedure yourself.

**New branch name.** Use the argument if one was given; otherwise `<source_branch>-clean`, where `<source_branch>` is the branch checked out now.

## Resolve the base first

**If the task gives a base** (a commit hash or a ref), that is `<base>`: use it exactly as given and skip the rest of this section. Whoever passed it knows which commit the branch was cut from; the local trunk may be behind it.

Otherwise `<base>` is the commit this branch was cut from: its merge-base with the trunk. Do not assume the trunk is `main`, and do not take the local trunk when there is a remote one: a local `main` that nobody pulled is behind, and a history rebuilt on it re-commits other people's merged work as part of this change. Resolve it once, then use that value wherever `<base>` appears below:

```bash
trunk=$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)
if [ -z "$trunk" ]; then
  for candidate in origin/main origin/master origin/trunk origin/develop main master trunk develop; do
    if git rev-parse --verify --quiet "$candidate^{commit}" >/dev/null; then
      trunk=$candidate
      break
    fi
  done
fi
base=
[ -n "$trunk" ] && base=$(git merge-base HEAD "$trunk")
printf 'trunk %s, base %s\n' "${trunk:-NOT FOUND}" "${base:-NOT FOUND}"
```

- `refs/remotes/origin/HEAD` is authoritative — it names the remote's default branch, such as `origin/main`, and is used as that remote ref. If it looks stale, run `git remote set-head origin --auto` once and re-read it.
- When it is unset, the remote's `main`, `master`, `trunk` or `develop` comes next, and a local branch of one of those names only after them: with a remote, the local one is the one that falls behind.
- If either line prints `NOT FOUND`, stop: do not guess a base and do not rewrite anything. Report that the trunk could not be found and ask for the base.

## Gather context first

Before changing anything, run and study these (using the resolved base):

- `git branch --show-current`
- `git status --short`
- `git log <base>..HEAD --oneline`
- `git diff <base>...HEAD --stat`

## Steps

1. **Validate the source branch**
   - Ensure there are no uncommitted changes or merge conflicts.
   - Do not rebase it. The clean branch starts at `<base>`, where this one did, however far the trunk has moved since.

2. **Analyze the diff**
   - Study all changes between the source branch and `<base>`.
   - Form a clear understanding of the final intended state.

3. **Create the clean branch**
   - Create a new branch off `<base>` using the new branch name.

4. **Plan the commit storyline**
   - Break the implementation into self-contained logical steps.
   - Each step should reflect a stage of development — as if writing a tutorial.

5. **Reimplement the work**
   - Recreate the changes on the clean branch, committing step by step.
   - Each commit must introduce a single coherent idea and include a clear commit message and description.
   - Use `git commit --no-verify` for all intermediate commits. Pre-commit hooks check tests, types, and imports that may not pass until the full implementation is complete. Do not waste time fixing issues in intermediate commits that will be resolved by later commits.
   - Never run the test suite, a subset of it, or lint on an intermediate commit, even when the task asks for every commit to be green. The most an intermediate commit gets is one run of the repo's typecheck, to confirm the split compiles. Plan the split by reading imports rather than by typechecking candidate groupings.

6. **Verify correctness**
   - Confirm the final state exactly matches the source branch.
   - Run the final commit without `--no-verify` to ensure all checks pass.
   - Run the full test suite at most once, on the final commit, and skip it when the task says the caller runs it. A final tree identical to the source branch behaves like the source branch; CI on the pull request tests it again.

## Rules

- The end state of the clean branch must be identical to the source branch. That includes the changelog: carry each entry over word for word, in the commit that completes the change it describes, and write no new ones.
- Write commits in the style of conventional commits.

## Report

Finish with a short report: the new branch name, the base (the commit the clean branch starts from, and whether it was given or resolved, and how), the ordered commit list, and confirmation that the final tree matches the source branch (or exactly where it diverges).
