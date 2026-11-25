---
name: continual-learning
description: "Incrementally mine new Cursor and omp transcripts and keep the repository's AGENTS.md.local \"Learned User Preferences\" / \"Learned Workspace Facts\" sections up to date. Worktree-safe: every git worktree shares the primary checkout's memory, index and run lock. Use when the continual-learning hook asks to run this skill, when the user asks to run continual learning, mine prior chats, or maintain AGENTS.md.local memory."
---

# Continual Learning

Keep `AGENTS.md.local` current by delegating the memory update flow to one `task` subagent. This skill is the omp counterpart of Cursor's `continual-learning` plugin. Learned memory lives in `AGENTS.md.local` (gitignored local overlay); do not write learned sections into shared `AGENTS.md`.

## Where the memory lives

The memory belongs to the repository, not to the checkout you happen to be in. In a linked git worktree, everything resolves to the **primary checkout**:

| What | Path |
|---|---|
| Memory | `<primary>/AGENTS.md.local` |
| Transcript index | `~/.local/state/continual-learning/<repository>/continual-learning-omp-index.json` |
| Run lock | `~/.local/state/continual-learning/<repository>/continual-learning-omp.lock` |

A worktree is disposable and `AGENTS.md.local` is gitignored, so a copy written into a worktree dies with it and no other checkout ever reads it. **Never create or edit `AGENTS.md.local` inside a linked worktree.** The index and the lock are kept outside the repository; the script prints where. Transcripts are stored per working directory, so the index remembers every worktree it has seen and keeps mining a worktree's sessions after the worktree is removed.

## The script owns the mechanics

`continual_learning.py`, next to this file, resolves the primary checkout, computes transcript locations, decides which transcripts are new, and holds the lock. **Never hand-roll what it does**: do not compute slugs, compare mtimes, or read or write the index or the lock yourself. Every verb prints JSON.

```
SCRIPT="<directory of this SKILL.md>/continual_learning.py"
python3 "$SCRIPT" --cwd <CWD> <verb>
```

| verb | does |
|---|---|
| `begin` | **First step of every run.** Takes the run lock, registers the current worktrees, creates the memory file if missing, and prints `memory_file`, `token`, and `pending` (the transcripts to mine, oldest first, at most 150 per run; `remaining_after_this_run` says how many wait for the next run). Exit 3 with `"busy": true` when another run holds the lock. |
| `finish --token <token>` | **Last step of every run, also when nothing was learned.** Records the `pending` transcripts as mined, prunes entries whose files are gone, releases the lock. |
| `abort --token <token>` | Releases the lock without recording anything. Use when the run cannot complete; the same transcripts are listed again next time. |
| `status` | Read-only: memory root, known worktrees, pending count, lock holder. |
| `register <path>...` | Adds worktree paths whose checkouts are already gone, so their old sessions are mined. Only on user request. |

Only one run at a time holds the lock, across all worktrees and sessions. A run that dies leaves a lock that expires after 45 minutes.

## Orchestration (parent)

1. Spawn exactly ONE `task` subagent with the full updater prompt from the section below (paste it verbatim, substituting `<CWD>` with the current working directory and `<SCRIPT>` with the absolute path of `continual_learning.py` next to this file; the subagent does not know where this skill is installed).
2. Return the updater's result verbatim. If it reports no updates, respond exactly: `No high-signal memory updates.`
3. Do not run the script, mine transcripts, or edit `AGENTS.md.local` in the parent flow.

## Updater prompt (hand to the `task` subagent)

You are the AGENTS.md.local memory updater for continual learning. Your working directory is `<CWD>`; it may be a linked git worktree, and the memory you maintain is NOT necessarily in it. Own the full update flow:

1. Run `python3 "<SCRIPT>" --cwd <CWD> begin` and read its JSON.
   - If it exits 3 with `"busy": true`, another learning run is in progress in some worktree of this repository and will cover the same transcripts. Change nothing and respond exactly: `No high-signal memory updates.`
   - Otherwise keep `token`, `memory_file`, and `pending`. From here on you hold the run lock: you MUST end with `finish` (or `abort` if you cannot complete), whatever happens.
2. Use `memory_file` exactly as printed for every read and write of the memory. It is an absolute path in the primary checkout. Never create or edit an `AGENTS.md.local` anywhere else, and never touch the index or lock files; the script owns them.
3. Read `memory_file`.
4. Mine only the transcripts listed in `pending` (each entry has an absolute `path`). Do not search for other transcripts. Transcripts are JSONL; focus on user messages (corrections, preferences, instructions) and durable workspace facts established during the session.
5. Extract only durable, reusable items:
   - recurring user preferences or corrections (not one-off task instructions)
   - stable workspace facts (tooling, conventions, credentials locations, workflows)
   - facts about the repository, not about one worktree: leave out worktree paths, branch names, and per-checkout ports or state
6. Update `memory_file` carefully:
   - re-read it immediately before writing and edit in place; never overwrite it from an earlier copy
   - update matching bullets in place rather than appending duplicates
   - add only net-new bullets; deduplicate semantically similar bullets
   - keep each learned section to at most 12 bullets, plain bullet points only
   - keep ONLY the sections `## Learned User Preferences` and `## Learned Workspace Facts`; never edit shared `AGENTS.md`
7. Run `python3 "<SCRIPT>" --cwd <CWD> finish --token <token>`, also when the memory is unchanged. If you could not read the pending transcripts or could not complete the update, run `abort --token <token>` instead so they are mined next time.
8. Guardrails:
   - no evidence/confidence tags, process notes, rationale, or metadata blocks in the memory file
   - exclude secrets, private data, one-off instructions, and transient details
9. If no meaningful updates exist, respond exactly: `No high-signal memory updates.` Otherwise summarize the bullets you added or changed in one or two sentences, and mention `remaining_after_this_run` when it is above zero.
