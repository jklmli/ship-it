#!/usr/bin/env python3
"""Mechanics for the continual-learning skill: where the memory lives, which
transcripts are new, and who may write.

Learned memory belongs to the repository, not to one checkout. Every linked git
worktree resolves to the primary checkout, so all of them share

    <primary>/AGENTS.md.local                 the memory
    <state>/continual-learning-omp-index.json  mined transcripts
    <state>/continual-learning-omp.lock        the run lock

`<state>` is outside the repository: ~/.local/state/continual-learning/<slug>/
($XDG_STATE_HOME moves it), where <slug> is the primary checkout's path with
every character that is not a letter or digit turned into "-", then "-" and the
first 8 hex digits of the path's SHA-1, so two paths never share a folder. The
session hook computes the same folder; keep the two in step.

Sessions are stored per working directory, so the index also remembers every
directory it has seen (`workspaces`): a worktree's transcripts are still mined
after the worktree itself is removed. Directories arrive three ways: the live
checkouts git lists at `begin`, the markers the session hook drops in
`continual-learning-omp-workspaces/` (so a worktree created and removed between
two runs is not missed), and `register` for anything older than the hook.

Only one learning run at a time may hold the lock. `begin` takes it and prints
the transcripts to mine; `finish` records them as mined and releases it. A run
that dies leaves a lock that expires after LOCK_TTL_SECONDS; its transcripts
were never recorded, so the next run mines them again.

Every verb prints JSON. Exit 0 on success, 3 when another run holds the lock,
1 on any other refusal.
"""

import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import uuid

HOME = os.path.realpath(os.path.expanduser("~"))  # checkout paths are compared resolved
STATE_HOME = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"),
                          "continual-learning")
INDEX_NAME = "continual-learning-omp-index.json"
LOCK_NAME = "continual-learning-omp.lock"
MARKERS_NAME = "continual-learning-omp-workspaces"
MEMORY_NAME = "AGENTS.md.local"
MEMORY_TEMPLATE = "## Learned User Preferences\n\n## Learned Workspace Facts\n"
LOCK_TTL_SECONDS = 45 * 60
DEFAULT_LIMIT = 150
KEY_RE = re.compile(r"^(cursor|omp):([^/]+)/(.+)$")


def emit(payload, code=0):
    print(json.dumps(payload, indent=2))
    sys.exit(code)


def git(cwd, *args):
    try:
        result = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    except OSError:
        return None
    return result.stdout if result.returncode == 0 else None


def repo_worktrees(cwd):
    """Checkout paths of the repository holding `cwd`, primary first. `[cwd]` outside git."""
    listing = git(cwd, "worktree", "list", "--porcelain")
    paths = []
    bare = False
    for line in (listing or "").splitlines():
        if line.startswith("worktree "):
            paths.append(os.path.realpath(line[len("worktree "):]))
        elif line == "bare" and len(paths) == 1:
            bare = True
    if bare:
        # A bare primary has no working tree to hold the memory file.
        paths = paths[1:]
    return paths or [os.path.realpath(cwd)]


def omp_slug(path):
    if path == HOME:
        return "-"
    if path.startswith(HOME + os.sep):
        return "-" + os.path.relpath(path, HOME).replace(os.sep, "-")
    return "--" + path.strip(os.sep).replace(os.sep, "-") + "--"


def cursor_slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path.lstrip(os.sep))


def omp_session_roots():
    roots = [os.path.join(HOME, ".omp", "agent", "sessions")]
    profiles = os.path.join(HOME, ".omp", "profiles")
    if os.path.isdir(profiles):
        for name in sorted(os.listdir(profiles)):
            roots.append(os.path.join(profiles, name, "agent", "sessions"))
    return roots


def transcript_dirs(source, slug):
    if source == "cursor":
        return [os.path.join(HOME, ".cursor", "projects", slug, "agent-transcripts")]
    return [os.path.join(root, slug) for root in omp_session_roots()]


def scan(workspaces):
    """Map index key -> (path, mtime seconds) for every transcript of every workspace."""
    found = {}
    for workspace in workspaces:
        for source, slug in (("cursor", cursor_slug(workspace)), ("omp", omp_slug(workspace))):
            for base in transcript_dirs(source, slug):
                for directory, _, files in os.walk(base):
                    for name in files:
                        if not name.endswith(".jsonl"):
                            continue
                        path = os.path.join(directory, name)
                        try:
                            mtime = int(os.stat(path).st_mtime)
                        except OSError:
                            continue
                        key = f"{source}:{slug}/{os.path.relpath(path, base)}"
                        found[key] = (path, mtime)
    return found


def key_exists(key):
    match = KEY_RE.match(key)
    if not match:
        return True  # not ours to judge
    source, slug, rel = match.groups()
    return any(os.path.exists(os.path.join(base, rel)) for base in transcript_dirs(source, slug))


class Store:
    def __init__(self, cwd):
        self.cwd = os.path.realpath(cwd)
        self.worktrees = repo_worktrees(self.cwd)
        self.root = self.worktrees[0]
        slug = re.sub(r"[^A-Za-z0-9]", "-", self.root) + "-" + hashlib.sha1(self.root.encode()).hexdigest()[:8]
        self.state_dir = os.path.join(STATE_HOME, slug)
        self.index_path = os.path.join(self.state_dir, INDEX_NAME)
        self.lock_path = os.path.join(self.state_dir, LOCK_NAME)
        self.memory_path = os.path.join(self.root, MEMORY_NAME)

    # --- index -----------------------------------------------------------
    def load_index(self):
        try:
            with open(self.index_path, encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            data = {}
        transcripts = {}
        # Version 1 keys carried no workspace (`omp/<rel>`): they are the primary checkout's.
        legacy = {"cursor/": f"cursor:{cursor_slug(self.root)}/", "omp/": f"omp:{omp_slug(self.root)}/"}
        for key, mtime in (data.get("transcripts") or {}).items():
            for old, new in legacy.items():
                if key.startswith(old):
                    key = new + key[len(old):]
                    break
            transcripts[key] = mtime
        workspaces = [path for path in data.get("workspaces") or [] if isinstance(path, str)]
        return {"version": 2, "workspaces": workspaces, "transcripts": transcripts}

    def save_index(self, index):
        os.makedirs(self.state_dir, exist_ok=True)
        temporary = f"{self.index_path}.{os.getpid()}.tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(index, handle, indent=2)
            handle.write("\n")
        os.replace(temporary, self.index_path)

    def marked_workspaces(self):
        """Session directories recorded by the hook, one small file each."""
        directory = os.path.join(self.state_dir, MARKERS_NAME)
        paths = []
        try:
            names = sorted(os.listdir(directory))
        except FileNotFoundError:
            return paths
        for name in names:
            try:
                with open(os.path.join(directory, name), encoding="utf-8") as handle:
                    path = handle.read().strip()
            except OSError:
                continue
            if os.path.isabs(path):
                paths.append(path)
        return paths

    def known_workspaces(self, index, extra=()):
        """Every directory whose sessions belong to this repository, primary checkout first."""
        ordered = []
        for path in [*self.worktrees, *index["workspaces"], *self.marked_workspaces(), *extra]:
            if path not in ordered:
                ordered.append(path)
        return ordered

    # --- lock ------------------------------------------------------------
    def read_lock(self):
        try:
            with open(self.lock_path, encoding="utf-8") as handle:
                text = handle.read()
            started = os.stat(self.lock_path).st_mtime
        except FileNotFoundError:
            return None
        try:
            holder = json.loads(text)
        except ValueError:
            holder = {}  # being written right now, or damaged: age comes from the file
        holder.setdefault("startedAt", started)
        holder["ageSeconds"] = int(time.time() - holder["startedAt"])
        return holder

    def acquire(self, payload):
        """Take the run lock. Returns None on success, else the live holder."""
        os.makedirs(self.state_dir, exist_ok=True)
        holder = None
        for _ in range(2):
            try:
                descriptor = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                holder = self.read_lock()
                if holder is None:
                    continue
                if holder["ageSeconds"] < LOCK_TTL_SECONDS:
                    return holder
                # Expired. Rename is atomic, so of several takers only one removes it.
                aside = f"{self.lock_path}.stale.{os.getpid()}"
                try:
                    os.rename(self.lock_path, aside)
                    os.unlink(aside)
                except FileNotFoundError:
                    pass
                continue
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2)
            return None
        return holder or {"ageSeconds": 0}

    def release(self, token):
        holder = self.read_lock()
        if holder is None or holder.get("token") != token:
            return False
        os.unlink(self.lock_path)
        return True


def describe(holder):
    return {
        "cwd": holder.get("cwd"),
        "pid": holder.get("pid"),
        "host": holder.get("host"),
        "age_minutes": holder["ageSeconds"] // 60,
        "expires_in_minutes": max(0, (LOCK_TTL_SECONDS - holder["ageSeconds"]) // 60),
    }


def cmd_begin(args):
    store = Store(args.cwd)
    token = uuid.uuid4().hex
    lock = {
        "token": token,
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "cwd": store.cwd,
        "startedAt": time.time(),
        "pending": {},
    }
    holder = store.acquire(lock)
    if holder is not None:
        emit({"ok": False, "busy": True, "holder": describe(holder), "memory_root": store.root}, 3)

    index = store.load_index()
    index["workspaces"] = store.known_workspaces(index)
    store.save_index(index)  # registers new worktrees and migrates version 1 keys

    found = scan(index["workspaces"])
    stale = [key for key, (_, mtime) in found.items() if mtime > index["transcripts"].get(key, -1)]
    stale.sort(key=lambda key: found[key][1])  # oldest first, so a capped backlog drains in order
    chosen = stale[: args.limit] if args.limit > 0 else stale

    # The mtime seen now is what `finish` records: a transcript still being
    # written during the run is newer by then and is mined again next time.
    lock["pending"] = {key: found[key][1] for key in chosen}
    temporary = f"{store.lock_path}.{os.getpid()}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(lock, handle, indent=2)
    os.replace(temporary, store.lock_path)

    created = False
    if not os.path.exists(store.memory_path):
        try:
            descriptor = os.open(store.memory_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(MEMORY_TEMPLATE)
            created = True
        except FileExistsError:
            pass

    emit({
        "ok": True,
        "token": token,
        "memory_root": store.root,
        "memory_file": store.memory_path,
        "memory_file_created": created,
        "index_file": store.index_path,
        "workspaces": index["workspaces"],
        "pending": [{"path": found[key][0], "key": key} for key in chosen],
        "pending_count": len(chosen),
        "remaining_after_this_run": len(stale) - len(chosen),
        "lock_expires_in_minutes": LOCK_TTL_SECONDS // 60,
    })


def cmd_finish(args):
    store = Store(args.cwd)
    holder = store.read_lock()
    if holder is None or holder.get("token") != args.token:
        emit({
            "ok": False,
            "error": "lock not held by this run (expired and taken over, or already finished); "
                     "index left unchanged, so these transcripts are mined again next run",
        }, 1)
    index = store.load_index()
    index["workspaces"] = store.known_workspaces(index)
    index["transcripts"].update(holder.get("pending") or {})
    missing = [key for key in index["transcripts"] if not key_exists(key)]
    for key in missing:
        del index["transcripts"][key]
    store.save_index(index)
    store.release(args.token)
    emit({"ok": True, "indexed": len(holder.get("pending") or {}), "pruned": len(missing),
          "index_file": store.index_path})


def cmd_abort(args):
    store = Store(args.cwd)
    emit({"ok": True, "released": store.release(args.token)})


def cmd_register(args):
    store = Store(args.cwd)
    token = uuid.uuid4().hex
    holder = store.acquire({"token": token, "pid": os.getpid(), "host": socket.gethostname(),
                            "cwd": store.cwd, "startedAt": time.time(), "pending": {}})
    if holder is not None:
        emit({"ok": False, "busy": True, "holder": describe(holder)}, 3)
    try:
        index = store.load_index()
        index["workspaces"] = store.known_workspaces(index, [os.path.realpath(path) for path in args.paths])
        store.save_index(index)
    finally:
        store.release(token)
    emit({"ok": True, "workspaces": index["workspaces"]})


def cmd_status(args):
    store = Store(args.cwd)
    index = store.load_index()
    workspaces = store.known_workspaces(index)
    found = scan(workspaces)
    holder = store.read_lock()
    emit({
        "ok": True,
        "cwd": store.cwd,
        "memory_root": store.root,
        "is_linked_worktree": any(
            store.cwd == path or store.cwd.startswith(path + os.sep) for path in store.worktrees[1:]
        ),
        "memory_file": store.memory_path,
        "memory_file_exists": os.path.exists(store.memory_path),
        "index_file": store.index_path,
        "workspaces": workspaces,
        "indexed": len(index["transcripts"]),
        "pending": sum(1 for key, (_, mtime) in found.items() if mtime > index["transcripts"].get(key, -1)),
        "lock": describe(holder) if holder else None,
        "lock_expired": bool(holder) and holder["ageSeconds"] >= LOCK_TTL_SECONDS,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cwd", default=os.getcwd(), help="any directory inside the repository (default: cwd)")
    verbs = parser.add_subparsers(dest="verb", required=True)

    begin = verbs.add_parser("begin", help="take the run lock and list transcripts to mine")
    begin.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                       help=f"most transcripts handed out per run, oldest first; 0 for all (default {DEFAULT_LIMIT})")
    begin.set_defaults(run=cmd_begin)

    finish = verbs.add_parser("finish", help="record the run's transcripts as mined and release the lock")
    finish.add_argument("--token", required=True)
    finish.set_defaults(run=cmd_finish)

    abort = verbs.add_parser("abort", help="release the lock without recording anything")
    abort.add_argument("--token", required=True)
    abort.set_defaults(run=cmd_abort)

    register = verbs.add_parser("register", help="remember worktree paths whose checkouts are already gone")
    register.add_argument("paths", nargs="+")
    register.set_defaults(run=cmd_register)

    status = verbs.add_parser("status", help="show where the memory lives and what is pending; changes nothing")
    status.set_defaults(run=cmd_status)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
