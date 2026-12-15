# Changelog

## 2026-12-15

**CI: the bundle test checks omp's current skill lookup order** -- CI failed on every pull
request because the test expected skills in `~/.claude/skills` to outrank those in
`~/.agents/skills`. The test now checks that omp looks in its own folder first, then
plugins, then the shared folder. It also checks that omp reports `Unknown skill` for a
skill found only in Claude Code's user folder. The README now explains that omp skips
that folder. The installer hasn't changed.
