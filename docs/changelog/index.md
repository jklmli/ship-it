# Changelog

## 2026-12-25

**omp: the reviewer agent can run code** -- omp's built-in `reviewer` may only read git
history, so every review in a sweep was done by reading, and an agent that ran the code
afterwards found two more bugs. A new extension, `extensions/reviewer-runs-code.ts`, replaces
that rule: the reviewer may run tests, the type checker and scratch scripts, but not edit the
checkout. It rebuilds the agent from the running omp's own copy at each session start, so omp's
updates to the reviewer still arrive. A `reviewer.md` you wrote yourself is left alone, and
`uninstall-omp.sh` deletes the generated one.

**review-sweep: a reviewer's brief no longer describes how the code behaves** -- a sweep passed
six full audits, then the pull request's review bot found that an unfinished job was priced on
blocks it never read. Every brief had said the code did this only for finished jobs, so no
reviewer checked the other case. A brief is now a plain `review-code` request: the range, the
skill, and for an audit the ledger's settled decisions. `ship-it` said to tell the reviewer what
the branch is for, and no longer does.

## 2026-12-16

**ship-it: pull request screenshots are saved under /tmp** -- the screenshots step did not
say where to save the images uploaded to a pull request, and an agent following it kept
leaving them in the user's `~/Downloads` folder. The skill now says to save them in a
directory under `/tmp` named for the branch, never in the repository, to leave them there
after the upload (the system clears `/tmp` by itself, and the user may want to open them
for a while), and to give the directory's path in the final report. The browser upload
reads files from `/tmp`: a text file and a PNG written there were uploaded into a page and
read back identical.

## 2026-12-15

**ship-it: the changelog, reviewer and clean-commit agents are named in the dispatch** --
a ship-it run could look stuck at its changelog step. When the orchestrating agent sent the
task without naming the `changelog` agent, the harness gave it to the general-purpose agent
without any error, and that agent spent 4.5 minutes and $1.35 without writing an entry; the
`changelog` agent writes the same entry in about 14 seconds. The skill now says to name the
agent in the dispatch itself (in omp, `agent: "changelog"` inside the task item) for the
`changelog`, `reviewer` and `clean-commit` agents, and to check which agent the result names
and dispatch again when it is the wrong one.

**changelog: only the top of an existing changelog is read** -- the skill said to read the
three newest entries, and an agent following it paged through a 537 KB, 5,771-line
changelog before writing anything. It now reads from the top of the file to the end of the
first section that holds an entry and stops there, whatever the file's size.

**CI: the bundle test checks omp's current skill lookup order** -- CI failed on every pull
request because the test expected skills in `~/.claude/skills` to outrank those in
`~/.agents/skills`. The test now checks that omp looks in its own folder first, then
plugins, then the shared folder. It also checks that omp reports `Unknown skill` for a
skill found only in Claude Code's user folder. The README now explains that omp skips
that folder. The installer hasn't changed.
