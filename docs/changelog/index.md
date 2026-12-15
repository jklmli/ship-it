# Changelog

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
