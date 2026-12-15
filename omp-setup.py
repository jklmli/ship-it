#!/usr/bin/env python3
"""Install or uninstall this bundle for omp. Run through install-omp.sh and
uninstall-omp.sh, from a clone that stays where it is.

Nothing is copied. The clone is the installed copy: omp and every other agent
reach it through links, so `git pull` is the update and an edit made through
any of those links is an edit in the repository.

Install does seven things, and checks each before changing anything:
  1. links the clone into omp as a plugin, which gives omp the skills, the
     clean-commit and changelog task agents and the continual-learning hook
  2. links each skill into ~/.agents/skills, the folder other agents share
  3. adds AGENTS.md.local to the files omp loads into every session
  4. keeps AGENTS.md.local out of git, through the global ignore file
  5. reports the model the `commit` role uses, and sets it when asked
  6. reports the model omp's `reviewer` agent uses, and when asked sets the
     `REVIEW` role and points that agent at it
  7. reports the model the `COPYWRITE` role uses, which the changelog agent
     runs on, and sets it when asked

Everything install changes is written to a receipt in omp's agent directory:
the plugin it linked, each link it made, the settings entry it added, the
ignore lines it appended. What a link had to replace is kept beside the
receipt. Uninstall undoes exactly what the receipt lists and puts back what
was replaced; things that were already in place are never recorded.
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

BUNDLE = os.path.dirname(os.path.realpath(__file__))
DEST = os.environ.get("PI_CODING_AGENT_DIR") or os.path.expanduser("~/.omp/agent")
SHARED = os.path.expanduser("~/.agents/skills")
RECEIPT = os.path.join(DEST, "agent-skills.receipt.json")
REPLACED = os.path.join(DEST, "agent-skills-replaced")
MEMORY_FILE = "AGENTS.md.local"
IGNORES = (  # pattern, and a path it must cover
    ("AGENTS.md.local", "AGENTS.md.local"),
)
OVERRIDES = "task.agentModelOverrides"  # omp: agent name -> the model, or "@role", it runs on
REVIEW_ROLE = "REVIEW"  # omp matches role names by case
COPYWRITE_ROLE = "COPYWRITE"  # agents/changelog.md names it
JUNK = ("__pycache__", ".DS_Store")
PARTS = ("plugin", "links", "moved", "settings", "ignore")

problems = []


def say(status, text):
    print(f"{status:<11} {text}")


def fail(text):
    problems.append(text)
    say("FAILED", text)


def plugin_name():
    with open(os.path.join(BUNDLE, "package.json")) as handle:
        return json.load(handle)["name"]


def skills():
    folder = os.path.join(BUNDLE, "skills")
    return sorted(name for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name, "SKILL.md")))


def agents():
    folder = os.path.join(BUNDLE, "agents")
    return sorted(name for name in os.listdir(folder) if name.endswith(".md"))


def omp(*args):
    return subprocess.run(["omp", *args], capture_output=True, text=True,
                          env={**os.environ, "PI_CODING_AGENT_DIR": DEST})


def have_omp(what):
    if shutil.which("omp"):
        return True
    fail(f"{what} (omp is not on PATH)")
    return False


# ---------- the receipt ----------

def load_receipt():
    try:
        with open(RECEIPT) as handle:
            receipt = json.load(handle)
        # "items" and "files" are from earlier installers that copied; this one cannot undo them.
        if not isinstance(receipt, dict) or "items" in receipt or "files" in receipt or not all(
                isinstance(receipt.get(part, {}), dict) for part in PARTS):
            raise ValueError
    except FileNotFoundError:
        receipt = {}
    except ValueError:
        sys.exit(f"FAILED      {RECEIPT} is not readable as a receipt. Nothing was changed. "
                 "Fix or delete it; without it, later runs treat what is installed as yours.")
    for part in PARTS:
        receipt.setdefault(part, {})
    return receipt


def save_receipt(receipt):
    if not any(receipt[part] for part in PARTS):
        if os.path.exists(RECEIPT):
            os.remove(RECEIPT)
        return
    os.makedirs(DEST, exist_ok=True)
    scratch = RECEIPT + ".tmp"
    with open(scratch, "w") as handle:
        json.dump(receipt, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(scratch, RECEIPT)


# ---------- 1. the omp plugin ----------

def linked_plugin(name):
    """Where omp has the plugin of this name from, or None. Raises when omp cannot say."""
    done = omp("plugin", "list", "--json")
    if done.returncode != 0:
        raise RuntimeError("omp plugin list failed")
    for entry in json.loads(done.stdout).get("npm", []):
        if entry.get("name") == name:
            return os.path.realpath(entry["path"])
    return None


def install_plugin(receipt, force):
    name = plugin_name()
    label = f"omp plugin {name} -> {BUNDLE}"
    if not have_omp(label):
        return
    try:
        current = linked_plugin(name)
    except (RuntimeError, ValueError, KeyError, AttributeError, TypeError):
        fail(f"{label} (could not list omp's plugins; try: omp plugin list)")
        return
    ours = receipt["plugin"].get("path")
    if current == BUNDLE:
        say("up to date", label)
        return
    if current is not None and current != ours and not force:
        problems.append(name)
        say("SKIPPED", f"omp already has a plugin named {name}, from {current}; --force points it at this clone")
        return
    if omp("plugin", "link", BUNDLE).returncode != 0:
        fail(f"{label} (omp refused; try: omp plugin link {BUNDLE})")
        return
    receipt["plugin"] = {"name": name, "path": BUNDLE}
    save_receipt(receipt)
    say("linked", label)


def uninstall_plugin(receipt):
    mine = receipt["plugin"]
    if not mine:
        return
    label = f"omp plugin {mine['name']}"
    if not have_omp(label):
        return
    try:
        current = linked_plugin(mine["name"])
    except (RuntimeError, ValueError, KeyError, AttributeError, TypeError):
        fail(f"{label} (could not list omp's plugins; try: omp plugin list)")
        return
    if current is None and os.path.exists(mine["path"]):
        say("already", f"{label} is not installed")
    elif current is None:
        # The clone it pointed at is gone. omp does not list such a plugin and
        # will not uninstall it, so point it at this clone first.
        if omp("plugin", "link", BUNDLE).returncode == 0 and omp("plugin", "uninstall", mine["name"]).returncode == 0:
            say("unlinked", f"{label} (its clone at {mine['path']} was gone)")
        else:
            fail(f"{label} (omp refused; try: omp plugin uninstall {mine['name']})")
            return
    elif current != os.path.realpath(mine["path"]):
        say("left", f"{label} now comes from {current}, which is not what this bundle linked")
    elif omp("plugin", "uninstall", mine["name"]).returncode != 0:
        fail(f"{label} (omp refused; try: omp plugin uninstall {mine['name']})")
        return
    else:
        say("unlinked", label)
    receipt["plugin"] = {}


# ---------- 2. links ----------

def digest(path):
    """Hash of a file, or of everything in a folder with its relative path. A
    symlink hashes as a link, never as what it points to."""
    total = hashlib.sha256()
    if os.path.islink(path):
        total.update(b"link:" + os.readlink(path).encode())
    elif os.path.isdir(path):
        for folder, names, files in os.walk(path):
            links = [n for n in names if os.path.islink(os.path.join(folder, n))]
            names[:] = sorted(n for n in names if n not in JUNK and n not in links)
            for name in names:
                total.update(os.path.relpath(os.path.join(folder, name), path).encode() + b"/\0")
            for name in sorted(f for f in files + links if f not in JUNK):
                full = os.path.join(folder, name)
                total.update(os.path.relpath(full, path).encode() + b"\0")
                total.update(digest(full).encode())
    else:
        with open(path, "rb") as handle:
            total.update(handle.read())
    return total.hexdigest()



def kept_path(link):
    return os.path.join(REPLACED, f"{os.path.basename(link)}-{hashlib.sha1(link.encode()).hexdigest()[:8]}")


def keep(link):
    """Move aside what a link is about to replace. The first thing kept at a
    place is the state before this bundle, and is what uninstall puts back; a
    later one that differs is kept beside it as <name>.1, <name>.2, never dropped."""
    kept = kept_path(link)
    count = 0
    while os.path.lexists(kept):
        if digest(kept) == digest(link):
            if os.path.isdir(link) and not os.path.islink(link):
                shutil.rmtree(link)
            else:
                os.remove(link)
            return
        count += 1
        kept = f"{kept_path(link)}.{count}"
    os.makedirs(os.path.dirname(kept), exist_ok=True)
    shutil.move(link, kept)


def make_link(receipt, link, target):
    os.makedirs(os.path.dirname(link), exist_ok=True)
    os.symlink(target, link)
    receipt["links"][link] = target
    save_receipt(receipt)


def remove_link(receipt, link):
    """Take away a link install made, if it is still that link, and put back
    what it stood in for. Returns False when it has been changed since."""
    target = receipt["links"][link]
    kept = kept_path(link)
    if os.path.islink(link) and os.readlink(link) == target:
        os.remove(link)
    elif os.path.lexists(link):
        return False
    if os.path.lexists(kept):
        shutil.move(kept, link)
        say("restored", f"{link} (what this bundle had replaced)")
    else:
        say("removed", link)
    del receipt["links"][link]
    return True


def wanted_links():
    """Where a link must exist for the bundle to be the copy in use, and when:
    always in the shared skills folder; in omp's own folders only to stand in
    for something of the same name there, which omp would load instead of the
    plugin's."""
    always, standins = {}, {}
    for name in skills():
        target = os.path.join(BUNDLE, "skills", name)
        always[os.path.join(SHARED, name)] = target
        standins[os.path.join(DEST, "skills", name)] = target
    for name in agents():
        standins[os.path.join(DEST, "agents", name)] = os.path.join(BUNDLE, "agents", name)
    return always, standins


def install_links(receipt, force):
    always, standins = wanted_links()
    wanted = {**always, **standins}
    for link in sorted(set(receipt["links"]) - set(wanted)):
        if not remove_link(receipt, link):
            say("left", f"{link} (the bundle no longer ships it, but it has been changed since it was linked; "
                        f"what the link replaced, if anything, is in {kept_path(link)})")
            del receipt["links"][link]
    for link, target in sorted(wanted.items()):
        ours = receipt["links"].get(link)
        present = os.path.lexists(link)
        if present and os.path.realpath(link) == os.path.realpath(target):
            if link in always:
                say("up to date", link)
            continue
        if ours is not None and os.path.islink(link) and os.readlink(link) == ours:
            os.remove(link)  # ours, pointing at where the clone used to be
            make_link(receipt, link, target)
            say("relinked", f"{link} -> {target}")
            continue
        if not present:
            if link in always:
                make_link(receipt, link, target)
                say("linked", f"{link} -> {target}")
            continue
        if link in standins and not os.path.exists(link):
            continue  # a link to nowhere: omp skips it and loads the plugin's
        if not force:
            problems.append(link)
            why = ("something else by that name is there" if link in always else
                   "omp loads it instead of the bundle's, having the same name")
            say("SKIPPED", f"{link} ({why}; --force replaces it with a link to the bundle's and keeps the old one)")
            continue
        keep(link)
        make_link(receipt, link, target)
        say("replaced", f"{link} -> {target}")


def uninstall_links(receipt):
    for link in sorted(receipt["links"]):
        if not remove_link(receipt, link):
            problems.append(link)
            say("LEFT", f"{link} (changed since it was linked; what it replaced is in {kept_path(link)})")
        elif os.path.dirname(link) == SHARED and not os.path.lexists(link):
            remove_dangling_links(link)


def hooks():
    folder = os.path.join(BUNDLE, "extensions")
    return sorted(name for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name)))


def install_moved(receipt, force):
    """omp runs every hook file it finds, the plugin's and any in its own
    extensions folder, without matching them by name. A file there named like
    the bundle's hook is an older copy of it and would run beside the plugin's,
    so it is in the way whatever it contains, and the fix is to move it aside."""
    for name in hooks():
        path = os.path.join(DEST, "extensions", name)
        if not os.path.lexists(path):
            continue
        if not force:
            problems.append(path)
            say("SKIPPED", f"{path} (omp would run it as well as the plugin's hook of the same name; "
                           "--force moves it aside and keeps it)")
            continue
        keep(path)
        receipt["moved"][path] = True
        save_receipt(receipt)
        say("moved", f"{path} (kept; uninstall puts it back)")


def uninstall_moved(receipt):
    for path in sorted(receipt["moved"]):
        kept = kept_path(path)
        if os.path.lexists(path):
            say("left", f"{path} (something is there again; what was moved aside is in {kept})")
        elif os.path.lexists(kept):
            shutil.move(kept, path)
            say("restored", f"{path} (what this bundle had moved aside)")
        del receipt["moved"][path]


def remove_dangling_links(gone):
    """Other agents reach a skill in ~/.agents/skills through a link in their
    own skills folder. With that entry gone such a link points at nothing, so
    it goes too. A link to anything else, or one that still resolves, stays."""
    name = os.path.basename(gone)
    gone = os.path.join(os.path.realpath(os.path.dirname(gone)), name)
    home = os.path.expanduser("~")
    claude = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home, ".claude")
    places = [os.path.join(claude, "skills", name)]
    for pattern in (".*/skills", ".*/*/skills", ".config/*/skills"):
        places += glob.glob(os.path.join(home, pattern, name))
    for link in sorted(set(places)):
        if os.path.islink(link) and not os.path.exists(link) and os.path.realpath(link) == gone:
            os.remove(link)
            say("removed", f"{link} (a link to it)")


# ---------- 3, 5, 6 and 7. omp settings, through omp's own config command ----------

def read_settings(what):
    """The global layer only: a project's .omp/config.yml in the directory this
    runs from must not be copied into the global settings. A key that is not
    set is absent from the result."""
    if not have_omp(what):
        return None
    done = omp("config", "list", "--scope=global", "--json")
    try:
        if done.returncode != 0:
            raise ValueError
        return {key: entry.get("value") for key, entry in json.loads(done.stdout).items()}
    except (ValueError, AttributeError):
        fail(f"{what} (could not read omp's settings; try: omp config list --scope=global)")
        return None


def write_setting(key, value):
    """Sets the key, or removes it from the file when the value is None."""
    done = omp("config", "reset", key) if value is None else omp("config", "set", key, json.dumps(value))
    return done.returncode == 0


def set_entry(receipt, settings, key, name, value, what, label):
    """Puts one entry into a settings record, keeping the others. `settings` is
    updated too, so a second entry under the same key builds on the first.
    True when the entry is in place."""
    record = settings.get(key) or {}
    current = record.get(name)
    if current == value:
        say("up to date", label)
        return True
    if not write_setting(key, {**record, name: value}):
        fail(f"{what} (omp refused the setting {key})")
        return False
    mine = receipt["settings"].get(f"{key}.{name}")
    if mine and mine.get("set") == current:  # ours already: keep what was there before the first
        mine["set"] = value
    else:
        receipt["settings"][f"{key}.{name}"] = {
            "set": value, "previous": current, "key_was_absent": key not in settings}
    settings[key] = {**record, name: value}
    say("set", label)
    return True


def unset_entries(receipt, settings, key, entries):
    """Takes this bundle's entries out of one settings record in a single write,
    each back to what it replaced. `entries` is (name, what it is, what to call
    having nothing). False when omp refused, and the receipt is kept."""
    mine = {name: receipt["settings"].get(f"{key}.{name}") for name, _, _ in entries}
    if not any(mine.values()):
        return True
    record = dict(settings.get(key) or {})
    lines = []
    for name, what, nothing in entries:
        entry = mine[name]
        if not entry:
            continue
        if record.get(name) != entry["set"]:
            lines.append(("left", f"{what} runs on {record.get(name)}, which is not what this bundle set"))
            continue
        if entry["previous"]:
            record[name] = entry["previous"]
        else:
            del record[name]
        lines.append(("unset", f"{what} is back to {entry['previous'] or nothing}"))
    if any(status == "unset" for status, _ in lines):
        created = any(entry.get("key_was_absent") for entry in mine.values() if entry)
        if not write_setting(key, record or (None if created else {})):
            fail(f"{' and '.join(what for name, what, _ in entries if mine[name])} (omp refused the setting {key})")
            return False
    for status, text in lines:
        say(status, text)
    for name in mine:
        receipt["settings"].pop(f"{key}.{name}", None)
    return True


def install_settings(receipt, commit_model, review_model, copywrite_model):
    settings = read_settings("omp settings")
    if settings is None:
        return
    extra = settings.get("contextFiles.extra") or []
    label = f"omp loads {MEMORY_FILE} into every session"
    if MEMORY_FILE in extra:
        say("up to date", label)
    elif write_setting("contextFiles.extra", extra + [MEMORY_FILE]):
        receipt["settings"]["contextFiles.extra"] = {
            "added": MEMORY_FILE, "key_was_absent": "contextFiles.extra" not in settings}
        say("set", label)
    else:
        fail(f"{label} (omp refused the setting contextFiles.extra)")

    current = (settings.get("modelRoles") or {}).get("commit")
    if commit_model:
        set_entry(receipt, settings, "modelRoles", "commit", commit_model,
                  "commit role", f"commit role runs on {commit_model}")
    elif current:
        say("up to date", f"commit role runs on {current}")
    else:
        say("NOTE", "the commit role has no model, so the clean-commit agent runs on whatever "
                    "omp falls back to; pick one with --commit-model <provider/model>")

    # The reviewer agent is omp's own, so its model is routed in the settings, not in an agent file.
    alias = f"@{REVIEW_ROLE}"
    reviewer = (settings.get(OVERRIDES) or {}).get("reviewer")
    current = (settings.get("modelRoles") or {}).get(REVIEW_ROLE)
    if review_model:
        if set_entry(receipt, settings, "modelRoles", REVIEW_ROLE, review_model,
                     f"{REVIEW_ROLE} role", f"{REVIEW_ROLE} role runs on {review_model}"):
            set_entry(receipt, settings, OVERRIDES, "reviewer", alias,
                      "reviewer agent", f"omp's reviewer agent runs on the {REVIEW_ROLE} role")
    elif reviewer == alias and current:
        say("up to date", f"omp's reviewer agent runs on the {REVIEW_ROLE} role, {current}")
    elif reviewer:
        say("up to date", f"omp's reviewer agent runs on {reviewer}")
    else:
        say("NOTE", "omp's reviewer agent runs on omp's default for it; pick the model reviews "
                    "run on with --review-model <provider/model>")

    current = (settings.get("modelRoles") or {}).get(COPYWRITE_ROLE)
    if copywrite_model:
        set_entry(receipt, settings, "modelRoles", COPYWRITE_ROLE, copywrite_model,
                  f"{COPYWRITE_ROLE} role", f"{COPYWRITE_ROLE} role runs on {copywrite_model}")
    elif current:
        say("up to date", f"{COPYWRITE_ROLE} role runs on {current}")
    else:
        say("NOTE", f"the {COPYWRITE_ROLE} role has no model, so the changelog agent runs on whatever "
                    "omp falls back to; pick one with --copywrite-model <provider/model>")


def uninstall_settings(receipt):
    """Takes out only what install put in. A key install created, and that would
    be left empty, is removed from the file again."""
    if not receipt["settings"]:
        return
    settings = read_settings("omp settings")
    if settings is None:
        return
    mine = receipt["settings"].get("contextFiles.extra")
    if mine:
        extra = settings.get("contextFiles.extra") or []
        label = f"omp no longer loads {MEMORY_FILE}"
        if MEMORY_FILE not in extra:
            say("already", label)
        else:
            rest = [name for name in extra if name != MEMORY_FILE]
            if not write_setting("contextFiles.extra", rest or (None if mine.get("key_was_absent") else [])):
                fail(f"{label} (omp refused the setting contextFiles.extra)")
                return
            say("unset", label)
        del receipt["settings"]["contextFiles.extra"]
    # The agent first: it must not be left pointing at a role that is about to go.
    if not unset_entries(receipt, settings, OVERRIDES, (("reviewer", "omp's reviewer agent", "omp's default"),)):
        return
    unset_entries(receipt, settings, "modelRoles", (
        ("commit", "commit role", "no model"), (REVIEW_ROLE, f"{REVIEW_ROLE} role", "no model"),
        (COPYWRITE_ROLE, f"{COPYWRITE_ROLE} role", "no model")))


# ---------- 4. global git ignore ----------

class IgnoreProbe:
    """A throwaway repository: asks git itself which file holds the global
    ignores (so an include or the system config is seen) and what it ignores
    (so an equivalent pattern already there counts)."""

    def __enter__(self):
        self.repo = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.repo, ignore_errors=True)

    def file(self):
        done = subprocess.run(["git", "-C", self.repo, "config", "--type=path", "core.excludesfile"],
                              capture_output=True, text=True)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip()
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        return os.path.join(base, "git", "ignore")

    def ignores(self, sample):
        return subprocess.run(["git", "-C", self.repo, "check-ignore", "-q", sample]).returncode == 0


def read_bytes(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def install_ignores(receipt):
    if not shutil.which("git"):
        fail("git ignore entries (git is not on PATH)")
        return
    with IgnoreProbe() as probe:
        path = probe.file()
        for pattern, sample in IGNORES:
            if probe.ignores(sample):
                say("up to date", f"git ignores {pattern}")
                continue
            before = read_bytes(path)
            mine = receipt["ignore"].setdefault(
                path, {"patterns": [], "file_was_absent": before is None, "newline_added": False})
            if before and not before.endswith(b"\n"):
                before += b"\n"
                mine["newline_added"] = True
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write((before or b"") + pattern.encode() + b"\n")
            if pattern not in mine["patterns"]:
                mine["patterns"].append(pattern)
            if probe.ignores(sample):
                say("added", f"{pattern} to {path}")
            else:
                fail(f"added {pattern} to {path}, but git still does not ignore it")


def uninstall_ignores(receipt):
    """Removes the lines install appended and nothing else, so the file ends
    byte for byte as it would be had install never run."""
    for path, mine in list(receipt["ignore"].items()):
        text = read_bytes(path)
        if text is not None:
            appended_at = None
            for pattern in mine["patterns"]:
                line = pattern.encode() + b"\n"
                # The last one: install appended, and an earlier line is the user's.
                at = text.rfind(b"\n" + line) + 1 or (0 if text.startswith(line) else -1)
                if at >= 0:
                    text = text[:at] + text[at + len(line):]
                    appended_at = at if appended_at is None else min(appended_at, at)
                    say("removed", f"{pattern} from {path}")
                else:
                    say("already", f"{pattern} is not in {path}")
            # The newline install added to finish the last line goes too, unless
            # someone has written more after it and now relies on it.
            if mine.get("newline_added") and appended_at == len(text) and text.endswith(b"\n"):
                text = text[:-1]
            if mine.get("file_was_absent") and not text:
                os.remove(path)
            else:
                with open(path, "wb") as handle:
                    handle.write(text)
        del receipt["ignore"][path]


# ---------- verbs ----------

def remove_if_empty(folder):
    """Removes the folder when nothing at all is in it. What is kept inside is
    someone's data and is left exactly as it was, empty folders included."""
    if os.path.isdir(folder) and not os.listdir(folder):
        os.rmdir(folder)


def install(args):
    receipt = load_receipt()
    try:
        install_plugin(receipt, args.force)
        install_links(receipt, args.force)
        install_moved(receipt, args.force)
        install_settings(receipt, args.commit_model, args.review_model, args.copywrite_model)
        install_ignores(receipt)
    finally:
        save_receipt(receipt)
    print("Restart omp so it picks up the changes.")


def uninstall(args):
    if not os.path.exists(RECEIPT):
        print(f"Nothing to uninstall: no receipt at {RECEIPT}, so this bundle's setup changed nothing here.")
        return
    receipt = load_receipt()
    try:
        uninstall_links(receipt)
        uninstall_moved(receipt)
        uninstall_plugin(receipt)
        uninstall_settings(receipt)
        uninstall_ignores(receipt)
    finally:
        save_receipt(receipt)
    remove_if_empty(REPLACED)
    print("Restart omp so it picks up the changes.")


def main():
    parser = argparse.ArgumentParser(prog="omp-setup.py")
    verbs = parser.add_subparsers(dest="verb", required=True)
    installer = verbs.add_parser("install")
    installer.add_argument("--force", action="store_true",
                           help="replace what is in the way with a link to the bundle's; the old one is kept "
                                "and uninstall puts it back")
    installer.add_argument("--commit-model", metavar="<provider/model>",
                           help="the model the clean-commit agent runs on")
    installer.add_argument("--review-model", metavar="<provider/model>",
                           help="the model omp's reviewer agent runs on, through the `REVIEW` role")
    installer.add_argument("--copywrite-model", metavar="<provider/model>",
                           help="the model the changelog agent runs on")
    installer.set_defaults(run=install)
    verbs.add_parser("uninstall").set_defaults(run=uninstall)
    args = parser.parse_args()
    for flag in ("commit_model", "review_model", "copywrite_model"):
        if getattr(args, flag, None) == "":
            parser.error(f"--{flag.replace('_', '-')} needs a model, such as anthropic/claude-haiku-4-5")
    args.run(args)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
