# ship-it

The skills behind a "ship it" workflow: a task goes from a clean checkout to a pull request with a converged review, a readable commit history, green checks and answered review threads. The `ship-it` chain works in any git repository and is not tied to one agent harness; the table below says where a skill is narrower than that.

## Install

**With [omp](https://github.com/can1357/oh-my-pi):** clone it somewhere it can stay, and run one script.

```sh
git clone https://github.com/jklmli/ship-it.git
cd ship-it
./install-omp.sh

# and, to choose the model the history rewrite runs on:
./install-omp.sh --commit-model anthropic/claude-haiku-4-5

# and, to choose the model reviews run on:
./install-omp.sh --review-model anthropic/claude-haiku-4-5

# and, to choose the model changelog entries are written on:
./install-omp.sh --copywrite-model anthropic/claude-haiku-4-5
```

Nothing is copied. The script links the clone into omp as a plugin and into the skills folder other agents share, and sets omp up for it (see [omp setup](#omp-setup)). So:

- **Update:** `git pull`. The clone is the installed copy. When a pull adds or removes a skill, run `./install-omp.sh` again so the links in `~/.agents/skills` follow.
- **Change a skill:** edit it in the clone, or through any agent's link to it; it is the same file, and the change is in git.
- **Uninstall:** `./uninstall-omp.sh`.
- **Moved the clone?** Run `./install-omp.sh` again from its new place.

**With another agent** (Claude Code, Cursor, Codex and the rest): the [skills CLI](https://github.com/vercel-labs/skills) installs the skills alone, without a clone:

```sh
# every skill, user-level, for the agents you pick
npx skills add jklmli/ship-it --global --skill '*'

# or only the ship-it chain, into the current project
npx skills add jklmli/ship-it --skill ship-it review-sweep review-code clean-commit changelog
```

The skills CLI replaces a skill of the same name without asking and keeps no copy. For Claude Code it installs into `$CLAUDE_CONFIG_DIR/skills` when that variable is set, as it is inside an [Orca](https://github.com/stablyai/orca) terminal, and into `~/.claude/skills` otherwise.

## What is in the bundle

| Skill | What it does | Needs |
|---|---|---|
| `ship-it` | The whole flow: branch off the remote default branch, do the work, write the changelog entry, commit, review sweep, clean commit, push, PR, then loop until checks and review threads are settled. Merges only when told to. | `review-sweep`, `review-code`, `clean-commit`, `changelog`; `git`, `gh` |
| `review-sweep` | Review → fix → re-review until nothing is open, tracked in a findings ledger outside the repo, with a local dashboard. | `review-code`; `python3` |
| `review-code` | One read-only review of a diff: logic, edge cases, performance, dead code. | |
| `clean-commit` | Rebuilds a branch as a new branch with a narrative commit history and an identical final tree. | `git` |
| `changelog` | Writes an entry for every change someone would notice, in the repository's own changelog and format, or the input its changelog tool expects. Starts `docs/changelog/index.md` when the repository has none and is yours to shape. | |
| `continual-learning` | Mines past sessions for recurring corrections and durable repo facts, and keeps them in `AGENTS.md.local`. omp only. It reads Cursor's transcripts too when there are any, and writes nothing into Cursor's folders. Sessions in temporary folders (`/tmp` and the like) never trigger it. | `python3`, the omp extension below |
| `tailscale-share` | A tailnet link to a local dev server, one per git worktree. | `node`, `tailscale` |
| `clean-copy` | Cuts interface copy that should not be on the screen. | |

`ship-it` names the other four skills in its chain but does not carry copies of them: install all five together.

## What you need

**Command-line tools**

- `git`, and a remote named `origin` whose default branch is known locally (`git remote set-head origin --auto` sets it).
- [`gh`](https://cli.github.com), signed in (`gh auth status`) with access to the repository. `ship-it` uses it to open the PR, watch checks, read review threads through GraphQL and merge.
- `python3`, standard library only, for `review-sweep` and `continual-learning`.
- `node` and the `tailscale` CLI, only for `tailscale-share`.

**From the agent harness**

- Subagents. `ship-it` sends every review to an agent that did not write the change, the changelog entry to another, and the history rewrite to a third. omp has a built-in `reviewer` agent, and `install-omp.sh` adds `changelog` and `clean-commit`. In a harness without those names the skills fall back to a fresh subagent that reads `review-code`, `changelog` or `clean-commit`. With no subagents at all the flow still runs, but the reviews are no longer independent.
- A browser the agent can drive, signed in to GitHub, for the one step `gh` cannot do: attaching before and after screenshots to a PR. Without it, a PR for a visible change goes out without screenshots.
- Port 8791 on localhost, free, for the `review-sweep` dashboard.

**From each repository**

These are not installed by anything; the skills read them from the repository they run in.

- An `AGENTS.md` (or `CLAUDE.md`) that states the merge gate as one command, for example `pnpm typecheck && pnpm lint && pnpm test:run`. `review-sweep` runs the gate after every sweep and `ship-it` runs it on the final branch. On its own the sweep script only detects `npm test`, `npm run typecheck` and `make test`; for anything else the agent sets the command (`review_sweep.py set test_cmd '<command>'`), and it can only set the right one if the repository says what it is.
- A typecheck command, if the language has one. `clean-commit` runs it on intermediate commits instead of the test suite.
- How to start the dev server and on which port, if the repository has a UI. Screenshots and `tailscale-share` need it.
- CI on pull requests. `ship-it` waits for every check on the head commit; a repository with no checks satisfies that at once.
- A PR template, optional. `ship-it` follows one when present.
- Nothing for the changelog. `changelog` uses the one the repository has, and starts `docs/changelog/index.md` when there is none. To stop that, say so in `AGENTS.md` or `AGENTS.md.local` ("this repository keeps no changelog"). It never starts one where the pull request goes to a repository you cannot push to, such as the upstream of a fork.

## Memory

The workflow leans on two files that the agent reads at the start of every session, and nothing else: in the setup these skills come from, omp's own memory backend and auto-learn are switched off.

- `AGENTS.md`, committed: build and test commands, safety rules, conventions the whole team shares.
- `AGENTS.md.local`, not committed: what the agent learned from your sessions, in two sections, `## Learned User Preferences` and `## Learned Workspace Facts`. `continual-learning` writes it. Every git worktree shares the copy in the primary checkout.

In omp, `./install-omp.sh` sets all of it up: the hook that asks for a learning run after enough turns and time have passed (10 turns and 120 minutes by default; `CONTINUAL_LEARNING_MIN_TURNS` and `CONTINUAL_LEARNING_MIN_MINUTES` change that), the omp setting that loads `AGENTS.md.local` into every session, and the global git ignore entry that keeps the file out of commits. The hook and the skill keep their own bookkeeping outside the repository, so nothing else needs ignoring.

The memory is per repository and per person. It starts empty in a new repository and fills in over the first few days of work; none of it ships in this bundle. Without it the skills run the same, but the agent re-learns your preferences each session.

## omp setup

`install-omp.sh` does the following, and checks each step before changing anything, so a second run changes nothing:

| Step | What it changes |
|---|---|
| Links the clone into omp as a plugin (`omp plugin link`) | omp loads the plugin's `skills/`, its `agents/clean-commit.md` and `agents/changelog.md`, and its two `extensions/` from the clone. `clean-commit` is what `ship-it` dispatches for the history rewrite; it runs on the `commit` model role, so the rewrite can use a cheaper model than the main session. `changelog` is what `ship-it` dispatches to write the changelog entry, and to rewrite it when a later fix changes what it describes; it runs on the `COPYWRITE` model role, so the prose can come from a different model than the code. `extensions/continual-learning.ts` is the `session_stop` hook that triggers `continual-learning`. `extensions/reviewer-runs-code.ts` lets omp's own `reviewer` agent run code; see [The reviewer agent](#the-reviewer-agent). |
| Links each skill into `~/.agents/skills/` | The folder agents share. An agent whose own skills folder links into it, which is how the skills CLI sets agents up, gets the clone's skills too. |
| Checks that omp will load them, and only them | omp loads one skill, and one agent, per name, and looks in its own `skills/` and `agents/` folders before a plugin's. Something of the same name there means the bundle's is not the one in use: the script names it and exits 1. With `--force` it replaces it with a link to the bundle's and keeps the old one. Hooks are different: omp runs every one it finds, so a `continual-learning.ts` in its own `extensions/` folder would run beside the plugin's. That is named too, and `--force` moves it aside. (omp does not read Claude Code's user skills folder, so nothing there gets in the way.) |
| Adds `AGENTS.md.local` to `contextFiles.extra` | omp loads the learned memory into every session. Other entries in the list are kept. |
| Adds `AGENTS.md.local` to the global git ignore file | Skipped when git already ignores it. The file is the one `core.excludesfile` names, or `~/.config/git/ignore`. |
| With `--commit-model <provider/model>`: sets `modelRoles.commit` | Other roles are kept. Without the flag it only reports the current model, or that none is set. |
| With `--review-model <provider/model>`: sets `modelRoles.REVIEW`, and `reviewer: "@REVIEW"` in `task.agentModelOverrides` | The `reviewer` agent is omp's own, so its model is routed through a setting where `clean-commit` names its role in its own file. Every `reviewer` omp spawns then runs on the `REVIEW` role, in any project and not only in a review sweep. omp matches role names by case, so the role is `REVIEW` and not `review`. Other roles and other agents' entries are kept. Without the flag it only reports what the reviewer agent runs on. |
| With `--copywrite-model <provider/model>`: sets `modelRoles.COPYWRITE` | The role `agents/changelog.md` names, in capitals for the same reason. Other roles are kept. Without the flag it only reports the current model, or that none is set. |

Settings are read and written with `omp config`, never by editing `config.yml`, and only the global settings are touched, whatever directory the script runs from. When omp writes a setting it rewrites `config.yml` and drops comments in it; that happens only on a run that has something to change. `PI_CODING_AGENT_DIR` moves the agent directory, as it does for omp itself.

### The reviewer agent

omp's built-in `reviewer` may only read git history, so it can suspect a bug but not reproduce one. omp can't extend a built-in agent, only replace it, and a hand-made copy goes out of date. So `extensions/reviewer-runs-code.ts` builds the replacement each time a session starts: it exports the reviewer the running omp ships, changes that one rule so it may run tests and scratch scripts but not edit the checkout, and writes `agents/reviewer.md` in omp's agent directory. After an omp update, the first session refreshes the file.

- A `reviewer.md` you wrote yourself is left alone, and stays the one omp uses.
- If an omp release rewords the rule, the file is left as it was and a warning names the extension to update.

### What install records, and uninstall

Everything the script changes goes into a receipt, `agent-skills.receipt.json` in the agent directory: the plugin it linked, each link it made, the settings entry it added, the ignore lines it appended. Something that was already in place is not in the receipt, because the script did not put it there.

- **Something in the way** is left alone and named, and the script exits 1: a skill of the same name already in `~/.agents/skills`, a same-named skill, agent or hook in omp's own folders, an omp plugin of the same name from somewhere else. `--force` replaces it with a link to the bundle's, or for a hook moves it aside, and keeps what was there in `agent-skills-replaced/`, every time, so nothing is lost by forcing twice. The exception is a plugin of the same name: `--force` points omp at this clone and keeps no record of where it pointed before.
- **Uninstall:** `./uninstall-omp.sh` undoes exactly what the receipt lists. It removes its links and puts back what each one first replaced, and unlinks the plugin. It also deletes the `agents/reviewer.md` the extension generated. From the settings and the ignore file it takes out only its own entries: the rest of a list stays, a key it created is removed again, and the ignore file ends byte for byte as it was. The `commit`, `REVIEW` and `COPYWRITE` roles, and the `reviewer` agent's entry, return to what they were before. Whatever you changed since stays as you left it and is named: a link you replaced, or a `commit`, review or `COPYWRITE` model you set yourself.

  One thing it removes that it did not create: a link in another agent's skills folder that pointed at an entry in `~/.agents/skills` it has just removed. Such a link would point at nothing.

### Tests

`python3 -m unittest discover -s tests -v` runs the installer end to end in sandbox homes under `tests/.tmp`: install, rerun, a moved clone, `--force`, uninstall, and where `continual-learning` keeps its state. The installer is exercised against a stand-in `omp`, and again against the real one when it is installed; that run also checks that omp loads the skills from the clone, and the order it looks for skills in, which the installer relies on. The hook tests need `bun`.

## Not bundled

Installed separately, and none of them is needed by `ship-it`:

- **[Orca](https://github.com/stablyai/orca)** installs its own skills (`orca-cli`, `orchestration`, `orca-linear`, `orca-computer-use`). Running several tasks at once, each in its own worktree, is Orca's job; `ship-it` only needs a clean checkout and does not care who made it.
- **[Paper](https://paper.design)**, for design work on a canvas. Install Paper Desktop, then register its MCP server with the agent (omp: `~/.omp/agent/mcp.json`):

  ```json
  { "mcpServers": { "paper": { "type": "stdio", "command": "/Users/<you>/.paper/bin/paper", "args": ["mcp"] } } }
  ```

- **Third-party skills** for UI work, from their own repositories: `vercel-labs/before-and-after`, `blader/humanizer`, and design and motion packs.

## Where state goes

| What | Where |
|---|---|
| `review-sweep` ledgers, event logs, dashboards | `~/.local/state/review-sweep/` (`$XDG_STATE_HOME`, or `$REVIEW_SWEEP_HOME`, moves it) |
| `tailscale-share` proxy logs and link records | `~/.cache/tailscale-share/` |
| `continual-learning` index, cadence and lock | `~/.local/state/continual-learning/<repository>/` (`$XDG_STATE_HOME` moves it) |
| Learned memory | `<primary checkout>/AGENTS.md.local` |

Nothing is written into the repository's tracked files except the commits you asked for. Those commits include the changelog entry.

## License

MIT. See [LICENSE](LICENSE). The `continual-learning` hook is derived from Cursor's MIT-licensed plugin of the same name; its notice is in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
