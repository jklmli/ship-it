---
name: tailscale-share
description: "Share a local dev server over Tailscale with `tailscale serve`, one link per git worktree. Use when the user asks for a Tailscale link, a tailnet link, a serve link, to share a preview or dev server with their phone or another device, or to clean up old Tailscale serve links."
---

# Tailscale share

Always use the script next to this file. Never hand-roll `tailscale serve`, a proxy, or the checks: each step below was a failure the first time it was done by hand.

```
SCRIPT="<directory of this SKILL.md>/share.mjs"
node "$SCRIPT" up --worktree <worktree path> --port <dev server port>   # prints the link
node "$SCRIPT" status                                                    # every link, what it points at, and whether that is alive
node "$SCRIPT" prune                                                     # turn off links whose local target is not listening
node "$SCRIPT" down --worktree <worktree path>
```

## Procedure

1. The dev server must already be running. Pass the port the FRONTEND listens on (Vite), not the API port: the frontend proxies `/api` itself.
2. Run `up`. It prints the link and two check results. Both must be `200`; if either is not, read the log in `~/.cache/tailscale-share/` and fix the cause before giving the user the link.
3. Give the user the printed link with the page path appended (for example `/dashboard`). Say that it is tailnet-only and plain HTTP, so clipboard copy buttons do not work over it.
4. Never reuse or turn off a link that `status` marks `(not started by this script)` unless the user asks: it may belong to another worktree's preview.

## Why the script exists

- Vite answers a non-localhost `Host` with `403 Blocked request`, so the link must go through a proxy that rewrites `Host` and passes websocket upgrades.
- Vite may listen on IPv6 only. A proxy that connects to `127.0.0.1` gets `ECONNREFUSED`; the script connects to `localhost`.
- Each link needs its own tailnet port. Port 80 and several others are usually taken; `up` picks the first free port from 8081.
- The proxy must outlive the agent session, so `up` starts it detached. Never run it as a foreground or session-bound job.
- A link belongs to a worktree. The proxy checks every 5 minutes that the worktree still exists and, once it is gone, turns its own link off and exits. Do not shorten the interval: the check is deliberately cheap.
- The tailnet hostname often does not resolve from an agent shell (`curl: Could not resolve host`). That is not a failure of the link. The script verifies through the proxy with a tailnet `Host` header and through the machine's tailnet IP instead.
- After a reboot the Tailscale serve configuration persists but the proxies do not: run `up` again for the worktrees still in use, then `prune`.
