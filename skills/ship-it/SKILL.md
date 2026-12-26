---
name: ship-it
description: Ship work as a reviewed pull request - fetch, require a clean working tree, start a fresh branch off the remote default branch before anything else, do the work, commit, run review-sweep until it converges, rebuild the history with clean-commit, then push and open a PR. Use when the user says "ship it", "ship this", or invokes /ship-it with a task to do and wants the review and clean-history flow. Halts and asks if the tree is already dirty.
argument-hint: [branch-name]
---

# Ship It

Takes a task to a pull request with every check green and every review thread answered. It starts from a clean working tree: fetch, then a new branch at the remote default branch, before anything else. A tree that is already dirty halts the flow until the user says what to do with it. Steps 0 to 7, always in this order, never skipped. The order is the point: nothing is written onto whatever branch the last task left checked out, review happens on rough commits because fixes are cheap there, and history is rewritten only once the content has stopped changing.

Stop and ask the user only when a step below says to. Otherwise carry on until step 7's exit conditions hold. Step 8, the merge, is not part of that run: it happens only when the user asks for it.

**Dispatching a named agent.** Steps 3 to 5 hand work to the `changelog`, `reviewer` and `clean-commit` agents. Where the harness has the agent, name it in the dispatch itself (in omp, `agent: "changelog"` inside the task item). A task sent with no agent name goes to the general-purpose agent without any error: it runs on the wrong model, has to find and read the skill itself, and took minutes over a changelog entry the `changelog` agent writes in seconds. Check which agent the harness says is running the task as soon as it shows one, and again on the result; if the harness has the agent the step asked for and another one ran, stop it, undo whatever it wrote (a changelog entry, a `<branch>-clean` branch, uncommitted edits) so the checkout is as it was before the dispatch, and dispatch again. Where the harness has no agent by that name, the fresh subagent each step allows instead is the right dispatch, and there is nothing to check.

## 0. Fetch and find the base

These are the first commands of the flow, before reading code, investigating or editing:

1. `git fetch origin`
2. `git status --short`

Base is the remote default branch: `git symbolic-ref --short refs/remotes/origin/HEAD`. That is `origin/main` in most repos and `origin/master` in older ones. If the ref is unset, run `git remote set-head origin --auto` and read it again. Never base on the branch that happens to be checked out; it may be an unrelated or already merged PR.

Then one of three cases:

- **Dirty tree** (anything modified, staged or untracked). Halt before touching anything. Show the user the `git status --short` output and the current branch, say that the flow only starts from a clean tree, and ask what they want: commit or stash the changes themselves, or have these changes shipped as the work. Do not stash, commit, switch branches or edit files while waiting. Guessing whether leftover changes belong to this task is how another task's work ends up in a PR.
- **Clean tree, and the request includes work to do.** Do steps 1 and 2 now, then do the work on the new branch, then continue at step 3.
- **Clean tree and no work was asked for.** Stop and say there is nothing to ship.

## 1. Check out the base

Do this straight after step 0. No file is edited and no investigation starts until steps 1 and 2 are done.

`git switch --detach <base>`.

Only when the user answered the dirty-tree question by saying those changes are the work to ship: the same command carries them along. If git refuses because a changed file differs between the current commit and the base, then, and only then:

1. `git stash push --include-untracked`
2. `git switch --detach <base>`
3. `git stash pop`

Conflicts on pop mean the work was written against code the base does not have. Resolve them if the intent is obvious; if resolving needs a decision about behaviour, stop and ask. Never `git checkout -- <file>`, `git reset --hard` or drop the stash to get past a conflict: that deletes the work being shipped.

## 2. Create the branch

`git switch -c <name>`. Use the argument if one was given. Otherwise name it for the change with a conventional prefix (`fix/…`, `feat/…`, `chore/…`, `docs/…`), kebab-case, no ticket numbers unless the repo's branches use them.

When the work is still to be done and the right name is not clear yet, name it from the request and carry on. `git branch -m <better-name>` fixes it any time before the first push.

Confirm with `git status -sb` that HEAD is the new branch and that it sits on the base. Only now start the work, if there is work to do.

## 3. Commit what is there

Before committing, dispatch the `changelog` agent (where the harness has no agent by that name, a fresh subagent told to follow the `changelog` skill). It decides whether this change gets an entry, finds the repository's changelog or starts one, and writes the entry. Never write the entry yourself: the agent runs on the model chosen for prose.

- Tell it the base as a commit hash: the output of `git merge-base HEAD <base>`.
- Tell it what the branch is for, in the terms the user asked for it, and what the diff cannot show: what was reported as wrong, a number you measured, a step an operator must take.
- Tell it the change is still uncommitted in the working tree, and not to stage or commit anything.

When it returns, read the entry against what you did. A wrong fact goes back to the agent with the correction; the wording is not yours to redo. The entry goes into this same commit.

One commit containing everything in scope, with an honest conventional-commit subject and a body saying what was broken and what changed. Do not split it or polish it: step 5 rewrites this history, and time spent here is thrown away.

Stage files by name. Never `git add -A`, which sweeps in files that are not part of this work.

## 4. Review sweep until it converges

Read the `review-sweep` skill and follow it exactly. It keeps sweeping until its `done` verb exits 0; that exit code is the only definition of converged.

What this flow adds on top of that skill:

- **Reviews are independent.** Every delta review of real code and every audit goes to a reviewer subagent that did not write the change (the built-in `reviewer` agent where the harness has one, otherwise a fresh subagent told to follow the `review-code` skill). Reviewing your own diff finds what you already knew. Give it the diff range, the ledger's Fixed and Deferred sections labelled as settled, and the constraints in the next bullet. Never describe how the code behaves (`review-sweep` says why). A delta that is only a comment or a rename you may review yourself.
- **Reviewers and fixers do not disturb running processes.** Tell every subagent not to start, stop or signal dev servers, and not to run builds that write into a directory a running process uses.
- **Run the gate before trusting a review.** Run the ledger's test command right after the first commit. A broken test suite is a Blocker the reviewer should not have to find.
- **Reproduce before fixing.** For each finding that claims a behaviour, make it happen first. A fix for something you only inferred cannot be shown to work.
- **Prove each new test fails without the fix.** Break the code, watch the test fail, restore. Do this in a throwaway worktree or a copy when a watcher or dev server reads the file: editing it in place, even for a second, can leave the running process on the broken version.
- **Triage as the sweep skill says.** Hedged, contrived and defense-in-depth findings go to Deferred with the reason. Do not fix them to make a reviewer happy; every fix restarts the audit.
- **A finding that needs a product or design decision** is not yours to settle. Stop and ask.
- **The changelog follows the fixes.** When a fix changes what the entry from step 3 describes, dispatch the `changelog` agent again before committing the fix, with the same base and what the fix changed. It rewrites the entry in place, and the rewrite goes into the same commit as the fix. Do not patch the entry yourself. The sweep itself never gets an entry.

## 5. Clean commit

Dispatch the `clean-commit` agent (where the harness has no agent by that name, a fresh subagent told to follow the `clean-commit` skill). Never rewrite the history yourself.

- New branch: `<branch>-clean`.
- Tell it what the branch does (it writes the commit messages), that the final tree must equal the source branch exactly, and not to push.
- Tell it the base as a commit hash: the output of `git merge-base <branch> origin/<default branch>`, which is the commit this branch was cut from. Not the local default branch, which is usually behind. Not `origin/<default branch>` by name either: it moves with every fetch, and a fetch in another worktree of the same repository is enough. A history rebuilt on the wrong base re-commits other people's merged work as part of this change, or reverts it, and the tree check below still passes.
- Tell it the checking budget: each intermediate commit only has to typecheck, checked once with the repo's typecheck command; no lint and no tests on intermediate commits, and no test suite at all from the agent. The tree-identity check carries the source branch's green gate over to the tip, you run the gate once there, and CI runs it again on the PR. Never ask for the test command at every commit: on a ten-commit branch that is ten full suites to prove what one proves.
- If something is running against the checkout, tell it to build the commits in a temporary worktree.

When it returns, check for yourself:

1. `git diff --stat <branch> <branch>-clean` prints nothing.
2. The gate passes on the new tip, run once. A rewrite changes commit dates; in a repo with files generated from git history, regenerate them now in their own commit after the last source commit.

Then make `<branch>-clean` the checked-out branch: remove the temporary worktree if one was used, and `git switch <branch>-clean`. The two trees are identical, so the switch changes no file and a running dev server does not notice. Every later step (the push, `gh pr create`, the fixes in step 7, the rebase in step 8) acts on the current branch; left on `<branch>`, review fixes land on a branch that was never pushed while the PR stays as it was.

## 6. Push and open the PR

`git push -u origin <branch>-clean`, then `gh pr create --base <default branch>`.

- Follow the repo's PR template if it has one. Otherwise: conventional-commit title, and a body with **Why** (the problem, in the terms the user reported it), **Changes**, **Test plan**, and **Known limits**.
- The test plan lists only checks that were actually run, with their results. For a bug fix include before and after.
- Known limits carries the Deferred findings a reviewer would care about. Leaving them out makes the PR look more finished than it is.
- A change you can see gets screenshots in the body, under **Screenshots**, placed after Changes. The most useful is a before and after of the same component: same viewport, same data, same state (sort, filter, scroll position), before from the base branch and after from the PR head, side by side in a two-column table. Add one pair per component that changed, and a pair at a narrow width when the layout responds to width. Take them from the running app, never from a mock.
  - To get "before" without disturbing a running dev server, serve the base branch's frontend from a temporary worktree on another port against the API that is already up, and remove the worktree and the server afterwards.
  - Save the screenshot files in a directory under `/tmp`, named for the branch, never in the repository. Leave them there after the upload: the system clears `/tmp` by itself, and the user may want to open them for a while. Give the directory's path in the final report.
  - Upload the screenshots to the PR itself, never to an image host or a branch. GitHub stores what is attached to a pull request with the repository's own permissions, so on a private repository only people with access can see them. `gh` has no upload command, so use a browser signed in to GitHub: open the PR, attach the files through the comment box's "Paste, drop, or click to add files" control, copy the `https://github.com/user-attachments/assets/…` URLs it writes into the box, clear the box without posting, and put the images in the description with `gh pr edit --body-file`. Then reload the PR and confirm each image loads.

## 7. Loop until the PR is satisfied

Opening the PR is not the end. Checks and reviewers answer over the next several minutes, and each push starts them again. Stay with it until all three of these hold at once, on the current head commit:

1. **Every check has passed.** All of them: CI, deploy, review bots, anything else the repo runs. Skipped is fine; pending and failed are not.
2. **No review thread is waiting on you.** Every unresolved thread ends with your message: a reply saying what you fixed, or a reasoned reply declining. Resolved threads need nothing.
3. **Nothing else is open.** No review asking for changes, and no top-level PR comment from a person or a review bot left unanswered.

The loop:

1. `gh pr checks <number> --watch` until no check is pending.
2. Read the check results, every review thread with its resolved state and last author (the GraphQL `reviewThreads` field has both; the REST comment list has neither), the reviews, and the top-level comments.
3. If the three conditions hold, stop. Otherwise act on everything outstanding, then go back to 1, because a push or a reply can bring new checks and new comments.

Acting on what is outstanding:

- **A check failed:** read its log before anything else. A failure in code this branch touched is this branch's: reproduce locally, fix, push. An unrelated, transient failure (a data source timing out during a deploy build) gets one re-run, named in the report; a second failure is a real problem to report, not to retry.
- **A review comment:** reproduce what it claims, then either fix it and reply on the thread with the commit and how you checked, or reply with the reason you are not changing it. Fixes that are more than a comment or a rename get an independent reviewer before they are pushed, as in step 4.
- **Never resolve a thread yourself.** The reviewer resolves what it accepts. A thread you declined stays open with your reply as its last message, and that counts as done.
- **A reviewer replies again** on a thread you had answered: the thread is waiting on you again.
- New commits keep the history clean: each one small, with a conventional subject, typechecking on its own.
- **A push that changes what the screenshots show:** retake the affected "after" shots and update the PR body in the same step, so the description never shows a state the branch no longer has.
- **A push that changes what the changelog entry describes:** dispatch the `changelog` agent to rewrite the entry before committing, as in step 4, and put the rewrite in the same commit.

Stop and ask the user instead of looping when a reviewer asks for a product or design decision, or when the same check fails twice for a reason you cannot fix from this branch.

## 8. Merge, only when told to

Never merge on your own initiative: step 7 ends with an open, satisfied PR. When the user says to merge, check the base first, every time, even if the PR was opened minutes ago:

1. `git fetch origin`, then compare the branch's merge base with the tip of the base branch: `git merge-base HEAD origin/<default branch>` against `git rev-parse origin/<default branch>`.
2. **Same commit:** the branch is on the latest base. Confirm step 7's three conditions still hold on the head commit, then merge.
3. **The base has moved:** rebase onto it before merging, even when GitHub reports no conflict, because a clean textual merge can still undo or break what the new commits did.
   - `git rebase origin/<default branch>`. Resolve conflicts when the intent is obvious; stop and ask when resolving needs a decision about behaviour.
   - Read what came in (`git log --oneline <old base>..origin/<default branch>`) and check the branch does not undo it. When it brought a dependency upgrade or a change to code this branch leans on, re-check the affected behaviour where it runs; a green suite is not proof.
   - Run the gate once on the rebased tip, then `git push --force-with-lease`.
   - Go back through step 7's loop on the new head: checks, review threads, and screenshots if the rebase changed what they show. Merge only when it is satisfied again.
4. Merge with the method the repository's earlier merges used (look at the base branch's recent history: merge commit, squash or rebase), with `gh pr merge <number>` and the matching flag. Never use an admin bypass unless the user approves it.
5. Confirm the PR reads as merged and name the merge commit. Then take down what this work started: dev servers, preview servers and shared links for the branch. Report any release or deploy the merge set off, with its state, without waiting for it unless asked.

## Final report

- PR link, with the state of every check on the head commit and of every review thread: resolved, or open with your reply last.
- The commit list.
- What the sweep changed, in plain words: each real problem it found in the first commit.
- What was deferred and why.
- Anything left behind: changes the user chose not to ship, the pre-rewrite local branch (safe to delete, never pushed), a process you restarted.
- The changelog: the entry's title and the file it went into, whether that file is new to the repository, or why there is no entry.
