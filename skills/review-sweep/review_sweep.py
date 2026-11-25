#!/usr/bin/env python3
"""review-sweep mechanics — deterministic helpers for the review-sweep skill.

Four verbs: check, row, event, done. Everything else is derived state the
script maintains internally (ledger scaffolding, dashboard JSON/HTML, server,
anchor advancement, audit recording, diffstat computation).

State lives in ~/.local/state/review-sweep/ (outside any repo; $XDG_STATE_HOME and
$REVIEW_SWEEP_HOME move it):
  <slug>.md            findings ledger (agent-authored findings; script-managed header/table)
  <slug>.events.jsonl  append-only telemetry
  <slug>.state.json    transient live state (in_progress), cleared when a sweep finalizes
  <slug>.json          dashboard data (derived from the ledger + state)
  <slug>.html          dashboard view (copied from the skill asset)
  archive/             ledgers of earlier branches, moved there by `check`

A ledger belongs to one branch (header `branch`). `check` on another branch
archives it and starts a fresh one, so settled findings from an unrelated
branch never leak into this one.

Usage: review_sweep.py <check|row|event|done> [args]   (run inside the target repo)
"""
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys

STATE = os.environ.get("REVIEW_SWEEP_HOME") or os.path.join(
    os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "review-sweep")
ASSET_HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
PORT = 8791


def out(obj, code=0):
    print(json.dumps(obj, indent=2))
    sys.exit(code)


def fail(msg, **extra):
    out({"ok": False, "error": msg, **extra}, 1)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def root():
    r = git("rev-parse", "--show-toplevel")
    if r.returncode != 0:
        fail("not inside a git repo")
    return r.stdout.strip()


def slugify(path):
    home = os.path.expanduser("~")
    rel = os.path.relpath(path, home)
    if rel.startswith(".."):
        rel = path
    return "-" + rel.strip("/").replace("/", "-")


def paths(slug):
    return {k: os.path.join(STATE, f"{slug}.{ext}") for k, ext in
            {"ledger": "md", "events": "events.jsonl", "state": "state.json",
             "json": "json", "html": "html"}.items()}


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------- ledger ----------

HEADER_RE = re.compile(r"^(\w[\w ]*?):\s*(.*)$")
FINDING_RE = re.compile(r"^- \[([ x])\] \((\w+)\) ([\w-]+): .*?found: sweep (\d+)")
SWEEPS_HEADER = ["| sweep | type | sha range | files | src +/- | test +/- | opened | closed | open B/M/m | gate |",
                 "|---|---|---|---|---|---|---|---|---|---|"]


def read_ledger(path):
    if not os.path.exists(path):
        return None
    header, sections, cur = {}, {}, None
    for line in open(path).read().splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            sections[cur] = []
        elif cur is None:
            m = HEADER_RE.match(line)
            if m:
                header[m.group(1).strip()] = m.group(2).strip()
        else:
            sections[cur].append(line)
    return {"header": header, "sections": sections}


def write_ledger(path, led):
    parts = ["# Review Findings", ""]
    parts += [f"{k}: {v}" for k, v in led["header"].items()]
    for name, lines in led["sections"].items():
        parts += ["", f"## {name}"] + lines
    open(path, "w").write("\n".join(parts).rstrip() + "\n")


def discover_cmds(r):
    test_cmd, verify_cmd = "(set me)", "none"
    pkg = os.path.join(r, "package.json")
    if os.path.exists(pkg):
        try:
            scripts = json.load(open(pkg)).get("scripts", {})
            if "test" in scripts:
                test_cmd = "npm test"
            if "typecheck" in scripts:
                verify_cmd = "npm run typecheck"
        except json.JSONDecodeError:
            pass
    if test_cmd == "(set me)" and os.path.exists(os.path.join(r, "Makefile")):
        if re.search(r"^test:", open(os.path.join(r, "Makefile")).read(), re.M):
            test_cmd = "make test"
    return test_cmd, verify_cmd


def default_merge_base():
    """Merge-base of HEAD with the default branch, or "" when none resolves."""
    for ref in ("origin/HEAD", "main", "master"):
        mb = git("merge-base", "HEAD", ref)
        if mb.returncode == 0 and mb.stdout.strip():
            return mb.stdout.strip()
    return ""


def current_branch():
    """Checked-out branch name, or "" on a detached HEAD."""
    return git("branch", "--show-current").stdout.strip()


def create_ledger(p, r):
    os.makedirs(STATE, exist_ok=True)
    test_cmd, verify_cmd = discover_cmds(r)
    led = {"header": {"sweep": "0", "branch": current_branch() or "none",
                      "last_reviewed_sha": "none", "last_full_review_sha": "none",
                      "test_cmd": test_cmd, "verify_cmd": verify_cmd},
           "sections": {"Open": [], "Fixed": [], "Deferred": [], "Sweeps": list(SWEEPS_HEADER)}}
    write_ledger(p["ledger"], led)
    return led


def archive_ledger(slug, p, branch):
    """Move every state file of this repo into archive/, tagged with the branch it belonged to."""
    dest = os.path.join(STATE, "archive")
    os.makedirs(dest, exist_ok=True)
    tag = re.sub(r"[^\w.-]+", "-", branch or "unknown") + "-" + datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    moved = []
    for f in p.values():
        if os.path.exists(f):
            target = os.path.join(dest, f"{os.path.basename(f)}.{tag}")
            shutil.move(f, target)
            moved.append(target)
    return moved


def rotate_for_branch(r, slug, p):
    """Keep the ledger only while it describes the checked-out branch.

    Returns (archived_files, note). A ledger is carried over to a differently
    named branch only when that branch holds the same tree as the ledger's
    anchor (a history rewrite such as clean-commit); otherwise it is archived
    and the caller creates a fresh one, which makes `check` report
    bootstrap_required.
    """
    led = read_ledger(p["ledger"])
    branch = current_branch()
    if led is None or not branch:
        return [], ""
    recorded = led["header"].get("branch", "")
    if recorded == branch:
        return [], ""
    last = led["header"].get("last_reviewed_sha", "none")
    anchored = last not in ("none", "") and git("cat-file", "-t", last).returncode == 0
    # A branch with no commits of its own can match an old anchor's tree by
    # accident (the old branch was squash-merged), so it never inherits.
    base = default_merge_base()
    has_own_commits = bool(base) and git("rev-list", "--count", f"{base}..HEAD").stdout.strip() not in ("", "0")
    if anchored and has_own_commits:
        # Same content under a new name (a history rewrite): the review still
        # applies. The rewritten branch may already have new commits on top,
        # so look for the anchor's tree anywhere in this branch's own history.
        anchor_tree = git("rev-parse", f"{last}^{{tree}}").stdout.strip()
        for sha in git("rev-list", f"{base}..HEAD").stdout.split():
            if git("rev-parse", f"{sha}^{{tree}}").stdout.strip() == anchor_tree:
                led["header"]["branch"] = branch
                led["header"]["last_reviewed_sha"] = sha
                write_ledger(p["ledger"], led)
                return [], f"ledger carried over from '{recorded or 'unknown'}': identical tree at {sha[:8]}"
    untouched = led["header"].get("sweep", "0") == "0" and not any(
        l.strip() for name in ("Open", "Fixed", "Deferred") for l in led["sections"].get(name, []))
    if not recorded and (untouched or (anchored and git("merge-base", "--is-ancestor", last, "HEAD").returncode == 0)):
        # Ledger from before branches were recorded that still fits this history.
        led["header"]["branch"] = branch
        write_ledger(p["ledger"], led)
        return [], ""
    return archive_ledger(slug, p, recorded), f"ledger of branch '{recorded or 'unknown'}' archived; fresh ledger for '{branch}'"


def parse_sweeps(led):
    rows = []
    for line in led["sections"].get("Sweeps", []):
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if len(cells) != 10 or not cells[0].isdigit():
            continue
        src = re.match(r"\+(\d+)/-(\d+)", cells[4])
        tst = re.match(r"\+(\d+)/-(\d+)", cells[5])
        opn = re.match(r"(\d+)/(\d+)/(\d+)", cells[8])
        rows.append({
            "n": int(cells[0]), "type": cells[1], "range": cells[2],
            "files": int(cells[3]),
            "src_add": int(src.group(1)) if src else 0, "src_del": int(src.group(2)) if src else 0,
            "test_add": int(tst.group(1)) if tst else 0, "test_del": int(tst.group(2)) if tst else 0,
            "opened": int(cells[6]), "closed": int(cells[7]),
            "open": {"Blocker": int(opn.group(1)), "Major": int(opn.group(2)),
                     "Minor": int(opn.group(3))} if opn else {"Blocker": 0, "Major": 0, "Minor": 0},
            "gate": cells[9]})
    return rows


def parse_themes(led):
    themes = {}
    for sec in ("Open", "Fixed"):
        for line in led["sections"].get(sec, []):
            m = FINDING_RE.match(line)
            if m:
                themes.setdefault(m.group(3), set()).add(int(m.group(4)))
    return {k: sorted(v) for k, v in sorted(themes.items())}


# ---------- dashboard emit (internal) ----------

def load_state(p):
    if os.path.exists(p["state"]):
        try:
            return json.load(open(p["state"]))
        except json.JSONDecodeError:
            pass
    return {}


def save_state(p, st):
    open(p["state"], "w").write(json.dumps(st, indent=2))


def server_running():
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect(("127.0.0.1", PORT))
        return True
    except OSError:
        return False
    finally:
        s.close()


def emit(r, slug, p, led):
    data = {"repo": os.path.basename(r), "generated_at": now_iso(),
            "sweeps": parse_sweeps(led), "themes": parse_themes(led)}
    audit = led["header"].get("convergence_audit", "")
    if audit:
        data["convergence_audit"] = audit
    ip = load_state(p).get("in_progress")
    if ip:
        data["in_progress"] = ip
    events, ip_since = [], None  # feed tail + when the live banner was last set
    if os.path.exists(p["events"]):
        with open(p["events"]) as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                events.append(ev)
                if ev.get("type") == "in_progress":
                    ip_since = ev.get("ts") if ev.get("in_progress") else None
    data["events"] = events[-50:]
    if ip and ip_since:
        data["in_progress_since"] = ip_since
    tmp = p["json"] + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, p["json"])
    if not os.path.exists(p["html"]) or os.path.getmtime(ASSET_HTML) > os.path.getmtime(p["html"]):
        shutil.copy(ASSET_HTML, p["html"])
    if not server_running():
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return f"http://localhost:{PORT}/"


def cmd_serve():
    """Restricted dashboard server: loopback only, no directory listings.
    GET /            -> the active dashboard (newest <slug>.json's sibling .html)
    GET /data.json   -> the active dashboard's data
    GET /<slug>.html | /<slug>.json -> explicit per-repo access
    Everything else (ledgers, event logs, state files, listings) is 404."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    def active_slug():
        jsons = [f for f in os.listdir(STATE) if f.endswith(".json") and not f.endswith(".state.json")]
        if not jsons:
            return None
        return max(jsons, key=lambda f: os.path.getmtime(os.path.join(STATE, f)))[:-5]

    class Handler(BaseHTTPRequestHandler):
        def reply(self, f, ctype):
            if not f or not os.path.isfile(f):
                self.send_error(404)
                return
            body = open(f, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                slug = active_slug()
                self.reply(slug and os.path.join(STATE, slug + ".html"), "text/html; charset=utf-8")
            elif path == "/data.json":
                slug = active_slug()
                self.reply(slug and os.path.join(STATE, slug + ".json"), "application/json")
            else:
                m = re.fullmatch(r"/([-\w]+)\.(html|json)", path)
                f = os.path.join(STATE, m.group(0).lstrip("/")) if m else None
                ctype = "text/html; charset=utf-8" if path.endswith(".html") else "application/json"
                self.reply(f, ctype)

        def log_message(self, *a):
            pass

    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


def load(r=None):
    r = r or root()
    slug = slugify(r)
    p = paths(slug)
    led = read_ledger(p["ledger"])
    created = False
    if led is None:
        led = create_ledger(p, r)
        created = True
    return r, slug, p, led, created


# ---------- verbs ----------

def cmd_check():
    r = root()
    archived, branch_note = rotate_for_branch(r, slugify(r), paths(slugify(r)))
    r, slug, p, led, created = load(r)
    dirty = [l for l in git("status", "--porcelain").stdout.splitlines() if l.strip()]
    merge_base = default_merge_base()
    last = led["header"].get("last_reviewed_sha", "none")
    anchor_ok, anchor_note = True, ""
    if last not in ("none", "") and git("cat-file", "-t", last).returncode == 0:
        if git("merge-base", "--is-ancestor", last, "HEAD").returncode != 0:
            anchor_ok = False
            anchor_note = "anchor not an ancestor of HEAD; history rewritten — run a full review this sweep"
            led["header"]["last_reviewed_sha"] = merge_base or "none"
            write_ledger(p["ledger"], led)
    out({"ok": True, "root": r, "slug": slug, "head": git("rev-parse", "--short", "HEAD").stdout.strip(),
         "branch": led["header"].get("branch"), "branch_note": branch_note, "archived": archived,
         "clean": not dirty, "dirty": dirty,
         "bootstrap_required": created, "ledger": p["ledger"],
         "test_cmd": led["header"].get("test_cmd"), "verify_cmd": led["header"].get("verify_cmd"),
         "last_reviewed_sha": led["header"].get("last_reviewed_sha"),
         "anchor_reset": not anchor_ok, "anchor_note": anchor_note,
         "merge_base": merge_base or "(repo root)",
         "dashboard_url": emit(r, slug, p, led)})


def cmd_row(a):
    r, slug, p, led, _ = load()
    rng, typ = a.pop("range"), a.pop("type")
    if ".." in rng and typ in ("sweep", "redesign"):
        # compute diffstat from the range; split test/ from src
        files = sa = sd = ta = td = 0
        for line in git("diff", "--numstat", rng).stdout.splitlines():
            c = line.split("\t")
            if len(c) < 3 or not c[0].isdigit():
                continue
            files += 1
            if c[2].startswith("test/"):
                ta, td = ta + int(c[0]), td + int(c[1])
            else:
                sa, sd = sa + int(c[0]), sd + int(c[1])
        a.update({"files": files, "src_add": sa, "src_del": sd, "test_add": ta, "test_del": td})
    n = len(parse_sweeps(led)) + 1
    line = (f"| {n} | {typ} | {rng} | {a['files']} | +{a['src_add']}/-{a['src_del']} | "
            f"+{a['test_add']}/-{a['test_del']} | {a['opened']} | {a['closed']} | "
            f"{a['open_b']}/{a['open_m']}/{a['open_n']} | {a['gate']} |")
    led["sections"].setdefault("Sweeps", list(SWEEPS_HEADER)).append(line)
    led["header"]["sweep"] = str(n)
    write_ledger(p["ledger"], led)
    st = load_state(p)  # a finalized sweep clears live state
    st.pop("in_progress", None)
    save_state(p, st)
    url = emit(r, slug, p, led)
    out({"ok": True, "sweep": n, "row": line, "url": url})


def cmd_event(payload):
    r, slug, p, led, _ = load()
    ev = json.loads(payload)
    ev.setdefault("ts", now_iso())
    if "type" not in ev:
        fail("event must have a type")
    t, note = ev["type"], ""
    sha = ev.get("sha")  # symbolic refs (e.g. "HEAD") rot once HEAD moves — pin the commit
    if isinstance(sha, str):
        res = git("rev-parse", "--verify", f"{sha}^{{commit}}")
        if res.returncode == 0 and res.stdout.strip() != sha:
            ev["sha"], note = res.stdout.strip(), f"sha resolved: {sha} -> {res.stdout.strip()[:8]}"
    os.makedirs(STATE, exist_ok=True)
    with open(p["events"], "a") as f:
        f.write(json.dumps(ev) + "\n")
    if t == "in_progress":
        st = load_state(p)
        ip = ev.get("in_progress")
        if ip:
            st["in_progress"] = ip
        else:
            st.pop("in_progress", None)
        save_state(p, st)
    elif t == "delta_review":
        head = git("rev-parse", "HEAD").stdout.strip()
        led["header"]["last_reviewed_sha"] = head
        write_ledger(p["ledger"], led)
        note = f"anchor advanced to {head[:8]}"
    elif t == "audit" and str(ev.get("result", "")).upper().startswith("PASS"):
        head = git("rev-parse", "--short", "HEAD").stdout.strip()
        led["header"]["convergence_audit"] = f"{head} PASS"
        write_ledger(p["ledger"], led)
        note = f"convergence audit recorded: {head} PASS"
    url = emit(r, slug, p, led)
    out({"ok": True, "event": ev, **({"note": note} if note else {}), "url": url})


def cmd_done():
    r, slug, p, led, _ = load()
    reasons = []
    open_n = sum(1 for l in led["sections"].get("Open", []) if l.startswith("- [ ]"))
    if open_n:
        reasons.append(f"{open_n} open findings")
    last_dr = None
    if os.path.exists(p["events"]):
        for line in open(p["events"]):
            try:
                ev = json.loads(line)
                if ev.get("type") == "delta_review":
                    last_dr = ev
            except json.JSONDecodeError:
                pass
    if last_dr is None:
        reasons.append("no delta review recorded")
    elif last_dr.get("opened", 1) > 0:
        reasons.append(f"last delta review opened {last_dr['opened']} findings")
    for key in ("test_cmd", "verify_cmd"):
        cmd = led["header"].get(key, "")
        if not cmd or cmd in ("none",):
            if key == "test_cmd":
                reasons.append("test_cmd not set in ledger header")
            continue
        if cmd == "(set me)":
            reasons.append("test_cmd not set in ledger header")
            continue
        # Through a shell: ledger commands carry env prefixes, quotes and `&&`.
        if subprocess.run(cmd, shell=True, cwd=r, capture_output=True).returncode != 0:
            reasons.append(f"{key} failed: {cmd}")
    if not led["header"].get("convergence_audit", "").endswith("PASS"):
        reasons.append('convergence audit not passed (run full-scope audit, then event \'{"type":"audit","result":"PASS"}\')')
    out({"ok": not reasons, "done": not reasons, "reasons": reasons}, 0 if not reasons else 1)


def cmd_set(key, value):  # internal escape hatch for header corrections (e.g. test_cmd)
    r, slug, p, led, _ = load()
    led["header"][key] = value
    write_ledger(p["ledger"], led)
    out({"ok": True, key: value})


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        fail(__doc__)
    cmd, rest = args[0], args[1:]
    if cmd == "check":
        cmd_check()
    elif cmd == "row":
        known = {"type": "sweep", "range": "none", "files": 0, "src_add": 0, "src_del": 0,
                 "test_add": 0, "test_del": 0, "opened": 0, "closed": 0,
                 "open_b": 0, "open_m": 0, "open_n": 0, "gate": "?"}
        for kv in rest:
            k, v = kv.split("=", 1)
            if k not in known:
                fail(f"unknown row field {k}", fields=sorted(known))
            known[k] = int(v) if isinstance(known[k], int) else v
        cmd_row(known)
    elif cmd == "event" and rest:
        cmd_event(rest[0])
    elif cmd == "done":
        cmd_done()
    elif cmd == "serve":
        cmd_serve()
    elif cmd == "set" and len(rest) == 2:
        cmd_set(rest[0], rest[1])
    else:
        fail(f"unknown subcommand: {cmd}", usage=__doc__)
