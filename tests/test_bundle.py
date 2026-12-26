"""End-to-end tests for the installer and for where continual-learning keeps
its state. Every test runs in its own sandbox home; nothing outside
tests/.tmp is touched.

    python3 -m unittest discover -s tests -v

Installer tests run against a stand-in `omp` (tests/fake-omp), and again
against the real one when it is installed. The hook tests need `bun`.

The sandbox lives under tests/.tmp, not the system temp folder: the hook
ignores sessions in temporary folders, which is itself tested.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRATCH = os.path.join(ROOT, "tests", ".tmp")
REAL_OMP = shutil.which("omp")
BUN = shutil.which("bun")
SKILLS = sorted(name for name in os.listdir(os.path.join(ROOT, "skills"))
                if os.path.isfile(os.path.join(ROOT, "skills", name, "SKILL.md")))
PLUGIN = "agent-skills"


def tree(*roots):
    """A hash of every file and link under the roots: path, kind and content."""
    total = hashlib.sha256()
    for root in roots:
        for folder, names, files in os.walk(root):
            names.sort()
            for name in sorted(files + [n for n in names if os.path.islink(os.path.join(folder, n))]):
                path = os.path.join(folder, name)
                total.update(path.encode() + b"\0")
                if os.path.islink(path):
                    total.update(b"link:" + os.readlink(path).encode())
                else:
                    with open(path, "rb") as handle:
                        total.update(handle.read())
    return total.hexdigest()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


def read(path):
    with open(path) as handle:
        return handle.read()


class Sandbox(unittest.TestCase):
    """A home folder with nothing in it, and the environment that points every
    program the installer runs at it."""

    real_omp = False

    def setUp(self):
        self.home = os.path.join(SCRATCH, uuid.uuid4().hex[:8])
        self.agent = os.path.join(self.home, ".omp", "agent")
        self.shared = os.path.join(self.home, ".agents", "skills")
        self.claude = os.path.join(self.home, "claude-config")
        self.ignore = os.path.join(self.home, "xdg", "git", "ignore")
        os.makedirs(self.home)
        write(os.path.join(self.home, "gitconfig"), "[user]\n\tname = Test\n\temail = test@example.com\n")
        self.addCleanup(shutil.rmtree, self.home, True)
        path = os.environ["PATH"]
        if not self.real_omp:
            path = os.path.join(ROOT, "tests", "fake-omp") + os.pathsep + path
        self.env = {
            "PATH": path, "HOME": self.home, "PI_CODING_AGENT_DIR": self.agent,
            "XDG_CONFIG_HOME": os.path.join(self.home, "xdg"), "XDG_STATE_HOME": os.path.join(self.home, "state"),
            "GIT_CONFIG_GLOBAL": os.path.join(self.home, "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
            "CLAUDE_CONFIG_DIR": self.claude,
        }

    def run_in(self, *command, env=None):
        """`env` adds to the sandbox's environment; a value of None takes the variable out."""
        merged = {key: value for key, value in {**self.env, **(env or {})}.items() if value is not None}
        done = subprocess.run(command, capture_output=True, text=True, env=merged, cwd=self.home)
        return done.returncode, done.stdout + done.stderr

    def install(self, *args, bundle=ROOT, env=None):
        return self.run_in(os.path.join(bundle, "install-omp.sh"), *args, env=env)

    def uninstall(self, bundle=ROOT, env=None):
        return self.run_in(os.path.join(bundle, "uninstall-omp.sh"), env=env)

    def settings(self):
        code, out = self.run_in("omp", "config", "list", "--scope=global", "--json")
        self.assertEqual(code, 0, out)
        return {key: entry["value"] for key, entry in json.loads(out).items()}

    def set_setting(self, key, value):
        code, out = self.run_in("omp", "config", "set", key, json.dumps(value))
        self.assertEqual(code, 0, out)

    def plugin(self):
        """The folder omp's plugin of the bundle's name comes from, or None."""
        code, out = self.run_in("omp", "plugin", "list", "--json")
        self.assertEqual(code, 0, out)
        for entry in json.loads(out).get("npm", []):
            if entry["name"] == PLUGIN:
                return os.path.realpath(entry["path"])
        return None

    def receipt(self):
        return json.loads(read(os.path.join(self.agent, "agent-skills.receipt.json")))

    def placed(self):
        return tree(self.shared, os.path.join(self.agent, "agents"), os.path.join(self.agent, "skills"), self.claude)

    def copy_of_bundle(self, name="bundle"):
        copy = os.path.join(self.home, name)
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", ".tmp", "__pycache__"))
        return copy

    def assert_linked_to(self, bundle):
        self.assertEqual(self.plugin(), bundle)
        self.assertEqual(sorted(os.listdir(self.shared)), SKILLS)
        for name in SKILLS:
            self.assertEqual(os.path.realpath(os.path.join(self.shared, name)), os.path.join(bundle, "skills", name))


class Install(Sandbox):
    def test_fresh_install_links_everything_is_repeatable_and_fully_undone(self):
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assert_linked_to(ROOT)
        self.assertFalse(os.path.exists(os.path.join(self.agent, "skills")))
        self.assertFalse(os.path.exists(os.path.join(self.agent, "agents")))
        self.assertEqual(self.settings()["contextFiles.extra"], ["AGENTS.md.local"])
        self.assertEqual(read(self.ignore), "AGENTS.md.local\n")

        before = self.placed(), self.receipt(), read(self.ignore), self.settings()
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertNotIn("linked ", out.replace("relinked", ""))
        self.assertEqual(before, (self.placed(), self.receipt(), read(self.ignore), self.settings()))

        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertEqual(os.listdir(self.shared), [])
        self.assertIsNone(self.plugin())
        self.assertFalse(os.path.exists(self.ignore))
        self.assertNotIn("contextFiles.extra", self.settings())
        self.assertFalse([name for name in os.listdir(self.agent) if name.startswith("agent-skills")])

    def test_what_was_there_before_is_kept_and_put_back_exactly(self):
        mine = os.path.join(self.shared, "ship-it", "SKILL.md")
        write(mine, "my own ship-it\n")
        write(self.ignore, "node_modules")  # no newline at the end
        self.set_setting("contextFiles.extra", ["NOTES.md"])
        self.set_setting("modelRoles", {"commit": "old/model", "smol": "small/model"})
        before = self.placed(), read(self.ignore), self.settings()

        code, out = self.install("--commit-model", "new/model")
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("SKIPPED"), 1, out)
        self.assertEqual(read(mine), "my own ship-it\n")

        code, out = self.install("--force", "--commit-model", "newer/model")
        self.assertEqual(code, 0, out)
        self.assert_linked_to(ROOT)
        self.assertEqual(self.settings()["contextFiles.extra"], ["NOTES.md", "AGENTS.md.local"])
        self.assertEqual(self.settings()["modelRoles"], {"commit": "newer/model", "smol": "small/model"})

        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertEqual(before, (self.placed(), read(self.ignore), self.settings()))

    def test_the_review_model_is_routed_through_a_role_and_put_back_exactly(self):
        self.set_setting("modelRoles", {"smol": "small/model"})
        self.set_setting("task.agentModelOverrides", {"scout": "@smol", "reviewer": "other/model"})
        before = self.settings()

        code, out = self.install("--review-model", "new/model")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings()["modelRoles"], {"smol": "small/model", "REVIEW": "new/model"})
        self.assertEqual(self.settings()["task.agentModelOverrides"], {"scout": "@smol", "reviewer": "@REVIEW"})

        receipt = self.receipt()
        code, out = self.install("--review-model", "new/model")
        self.assertEqual(code, 0, out)
        self.assertEqual(receipt, self.receipt())

        code, out = self.install("--review-model", "newer/model")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings()["modelRoles"]["REVIEW"], "newer/model")
        code, out = self.install()  # without the flag nothing is taken back
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings()["modelRoles"]["REVIEW"], "newer/model")

        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertEqual(before, self.settings())

    def test_settings_the_roles_created_are_removed_whichever_run_made_them(self):
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertNotIn("task.agentModelOverrides", self.settings())
        self.assertNotIn("modelRoles", self.settings())
        self.assertEqual(self.install("--commit-model", "commit/model")[0], 0)
        self.assertEqual(self.install("--review-model", "review/model")[0], 0)
        self.assertEqual(self.settings()["modelRoles"], {"commit": "commit/model", "REVIEW": "review/model"})
        self.assertEqual(self.settings()["task.agentModelOverrides"], {"reviewer": "@REVIEW"})

        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertNotIn("task.agentModelOverrides", self.settings())
        self.assertNotIn("modelRoles", self.settings())

    def test_the_copywrite_model_is_set_and_put_back_exactly(self):
        self.set_setting("modelRoles", {"COPYWRITE": "old/model", "smol": "small/model"})
        before = self.settings()

        code, out = self.install("--copywrite-model", "new/model")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.settings()["modelRoles"], {"COPYWRITE": "new/model", "smol": "small/model"})
        code, out = self.install()  # without the flag nothing is taken back
        self.assertEqual(code, 0, out)
        self.assertIn("COPYWRITE role runs on new/model", out)

        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertEqual(before, self.settings())

    def test_a_reviewer_model_changed_since_is_left_alone(self):
        self.assertEqual(self.install("--review-model", "review/model")[0], 0)
        self.set_setting("task.agentModelOverrides", {"reviewer": "mine/model"})

        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertIn("which is not what this bundle set", out)
        self.assertEqual(self.settings()["task.agentModelOverrides"], {"reviewer": "mine/model"})
        self.assertNotIn("modelRoles", self.settings())

    def test_a_second_force_never_loses_what_it_replaces(self):
        place = os.path.join(self.shared, "ship-it")
        write(os.path.join(place, "SKILL.md"), "original\n")
        self.assertEqual(self.install("--force")[0], 0)
        os.remove(place)
        write(os.path.join(place, "SKILL.md"), "put here after install\n")
        self.assertEqual(self.install()[0], 1)
        self.assertEqual(self.install("--force")[0], 0)
        kept = os.path.join(self.agent, "agent-skills-replaced")
        texts = [read(os.path.join(kept, name, "SKILL.md")) for name in os.listdir(kept)]
        self.assertEqual(sorted(texts), ["original\n", "put here after install\n"])
        self.assertEqual(self.uninstall()[0], 0)
        self.assertEqual(read(os.path.join(place, "SKILL.md")), "original\n")

    def test_the_clone_is_the_installed_copy(self):
        first = self.copy_of_bundle("first")
        self.assertEqual(self.install(bundle=first)[0], 0)
        with open(os.path.join(first, "skills", "ship-it", "SKILL.md"), "a") as handle:
            handle.write("edited in the clone\n")
        self.assertIn("edited in the clone", read(os.path.join(self.shared, "ship-it", "SKILL.md")))

        shutil.rmtree(os.path.join(first, "skills", "clean-copy"))
        code, out = self.install(bundle=first)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.lexists(os.path.join(self.shared, "clean-copy")))

        second = os.path.join(self.home, "second")
        os.rename(first, second)
        code, out = self.install(bundle=second)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.plugin(), second)
        self.assertEqual(os.path.realpath(os.path.join(self.shared, "ship-it")), os.path.join(second, "skills", "ship-it"))
        self.assertEqual(self.uninstall(bundle=second)[0], 0)
        self.assertEqual(os.listdir(self.shared), [])

    def test_something_omp_would_load_instead_fails_the_install(self):
        skill = os.path.join(self.agent, "skills", "ship-it", "SKILL.md")
        agent = os.path.join(self.agent, "agents", "clean-commit.md")
        hook = os.path.join(self.agent, "extensions", "continual-learning.ts")
        same = os.path.join(self.agent, "skills", "review-code")
        write(skill, "another ship-it\n")
        write(agent, "another clean-commit\n")
        write(hook, read(os.path.join(ROOT, "extensions", "continual-learning.ts")))  # would run twice
        shutil.copytree(os.path.join(ROOT, "skills", "review-code"), same)  # same today, stale after a pull
        os.symlink("/nowhere/at/all", os.path.join(self.agent, "skills", "changelog"))  # omp skips it
        write(os.path.join(self.claude, "skills", "changelog", "SKILL.md"), "claude's own, which omp does not read\n")

        code, out = self.install()
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("SKIPPED"), 4, out)
        self.assertEqual(read(skill), "another ship-it\n")
        self.assertTrue(os.path.isfile(hook))

        code, out = self.install("--force")
        self.assertEqual(code, 0, out)
        self.assertEqual(os.path.realpath(os.path.dirname(skill)), os.path.join(ROOT, "skills", "ship-it"))
        self.assertEqual(os.path.realpath(same), os.path.join(ROOT, "skills", "review-code"))
        self.assertEqual(os.path.realpath(agent), os.path.join(ROOT, "agents", "clean-commit.md"))
        self.assertFalse(os.path.lexists(hook))
        self.assertEqual(self.install()[0], 0)

        self.assertEqual(self.uninstall()[0], 0)
        self.assertEqual(read(skill), "another ship-it\n")
        self.assertEqual(read(agent), "another clean-commit\n")
        self.assertTrue(os.path.isfile(hook))
        self.assertTrue(os.path.isfile(os.path.join(same, "SKILL.md")) and not os.path.islink(same))

    def test_uninstall_still_works_after_the_clone_is_gone(self):
        first = self.copy_of_bundle("first")
        self.assertEqual(self.install(bundle=first)[0], 0)
        shutil.rmtree(first)
        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertEqual(os.listdir(self.shared), [])
        plugins = os.path.join(self.home, ".omp", "plugins", "node_modules")
        self.assertFalse(os.path.lexists(os.path.join(plugins, PLUGIN)))
        self.assertFalse(os.path.exists(os.path.join(self.agent, "agent-skills.receipt.json")))

    def test_a_receipt_this_installer_cannot_undo_stops_it(self):
        write(os.path.join(self.agent, "agent-skills.receipt.json"), json.dumps({"items": {"skills/ship-it": "abc"}}))
        for run in (self.install, self.uninstall):
            code, out = run()
            self.assertEqual(code, 1, out)
            self.assertIn("not readable as a receipt", out)
        self.assertFalse(os.path.exists(self.shared))

    def test_a_plugin_uninstalled_by_hand_is_not_brought_back(self):
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.run_in("omp", "plugin", "uninstall", PLUGIN)[0], 0)
        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertIn("is not installed", out)
        self.assertNotIn("was gone", out)
        self.assertIsNone(self.plugin())

    def test_an_ignore_line_added_twice_is_recorded_once(self):
        self.assertEqual(self.install()[0], 0)
        write(self.ignore, "")
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.receipt()["ignore"][self.ignore]["patterns"], ["AGENTS.md.local"])
        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertNotIn("is not in", out)
        self.assertFalse(os.path.exists(self.ignore))

    def test_what_is_kept_is_left_exactly_as_it_was(self):
        place = os.path.join(self.shared, "ship-it")
        write(os.path.join(place, "SKILL.md"), "original\n")
        os.makedirs(os.path.join(place, "assets", "empty"))
        self.assertEqual(self.install("--force")[0], 0)
        os.remove(place)
        write(os.path.join(place, "SKILL.md"), "put here after install\n")
        code, out = self.uninstall()
        self.assertEqual(code, 1, out)
        kept = os.path.join(self.agent, "agent-skills-replaced")
        self.assertTrue(os.path.isdir(os.path.join(kept, os.listdir(kept)[0], "assets", "empty")))

    def test_a_plugin_of_the_same_name_from_elsewhere_is_not_taken_over(self):
        other = self.copy_of_bundle("other")
        self.assertEqual(self.run_in("omp", "plugin", "link", other)[0], 0)
        code, out = self.install()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.plugin(), other)
        code, out = self.install("--force")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.plugin(), ROOT)

    def test_uninstall_takes_links_that_would_dangle_and_no_others(self):
        self.assertEqual(self.install()[0], 0)
        cursor = os.path.join(self.home, ".cursor", "skills")
        os.makedirs(cursor)
        os.symlink(os.path.join(self.shared, "ship-it"), os.path.join(cursor, "ship-it"))
        os.symlink("../../.agents/skills/changelog", os.path.join(cursor, "changelog"))
        write(os.path.join(self.home, "elsewhere", "SKILL.md"), "x\n")
        os.symlink(os.path.join(self.home, "elsewhere"), os.path.join(cursor, "review-sweep"))
        os.symlink("/nowhere/at/all", os.path.join(cursor, "review-code"))

        self.assertEqual(self.uninstall()[0], 0)
        self.assertEqual(sorted(os.listdir(cursor)), ["review-code", "review-sweep"])

    def test_arguments_are_checked_before_anything_changes(self):
        self.assertEqual(self.install("--bogus")[0], 2)
        self.assertEqual(self.install("--commit-model", "")[0], 2)
        self.assertEqual(self.install("--review-model", "")[0], 2)
        self.assertEqual(self.install("--copywrite-model", "")[0], 2)
        self.assertFalse(os.path.exists(self.shared))


class InstallWithoutOmp(Sandbox):
    def test_without_omp_the_rest_is_done_and_the_gap_is_reported(self):
        code, out = self.install(env={"PATH": self.tools("python3", "git", "sh", "dirname")})
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("FAILED"), 2, out)
        self.assertEqual(sorted(os.listdir(self.shared)), SKILLS)
        self.assertEqual(read(self.ignore), "AGENTS.md.local\n")

    def test_without_git_the_rest_is_done_and_the_gap_is_reported(self):
        tools = self.tools("python3", "sh", "dirname")
        os.symlink(os.path.join(ROOT, "tests", "fake-omp", "omp"), os.path.join(tools, "omp"))
        code, out = self.install(env={"PATH": tools})
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("FAILED"), 1, out)
        self.assertNotIn("Traceback", out)
        self.assertEqual(sorted(os.listdir(self.shared)), SKILLS)

    def tools(self, *names):
        """A PATH holding only the named programs."""
        folder = os.path.join(self.home, "tools")
        os.makedirs(folder)
        for name in names:
            os.symlink(shutil.which(name), os.path.join(folder, name))
        return folder

    def test_when_omp_cannot_list_nothing_is_guessed(self):
        code, out = self.install(env={"FAKE_OMP_FAIL": "list"})
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("FAILED"), 2, out)
        self.assertIsNone(self.plugin())
        self.assertEqual(self.receipt()["plugin"], {})


class InstallWithFailingOmp(Sandbox):
    def test_what_omp_refuses_is_reported_and_finished_by_the_next_run(self):
        code, out = self.install(env={"FAKE_OMP_FAIL": "set,link"})
        self.assertEqual(code, 1, out)
        self.assertEqual(out.count("FAILED"), 2, out)
        self.assertEqual(sorted(os.listdir(self.shared)), SKILLS)
        self.assertEqual((self.receipt()["settings"], self.receipt()["plugin"]), ({}, {}))
        self.assertEqual(self.install()[0], 0)
        self.assert_linked_to(ROOT)
        self.assertEqual(self.settings()["contextFiles.extra"], ["AGENTS.md.local"])

        code, out = self.uninstall(env={"FAKE_OMP_FAIL": "reset,set,uninstall"})
        self.assertEqual(code, 1, out)
        self.assertEqual(self.plugin(), ROOT)
        self.assertIn("contextFiles.extra", self.receipt()["settings"])
        self.assertEqual(self.uninstall()[0], 0)
        self.assertIsNone(self.plugin())
        self.assertNotIn("contextFiles.extra", self.settings())


@unittest.skipUnless(REAL_OMP, "omp is not installed")
class InstallWithRealOmp(Install):
    real_omp = True

    def loaded(self, name, env=None):
        return self.run_in("omp", "read", f"skill://{name}", env=env)[1]

    def test_omp_loads_the_skills_from_the_clone(self):
        self.assertEqual(self.install()[0], 0)
        header = self.loaded("ship-it").splitlines()[0]
        path = header[header.index("/"):].rstrip("]")
        self.assertEqual(os.path.realpath(path), os.path.join(ROOT, "skills", "ship-it", "SKILL.md"))

    def test_omp_prefers_its_own_folder_then_a_plugin_then_the_shared_one_and_skips_claudes(self):
        """The installer relies on this order: it stands in for same-named things
        in omp's own folders, and for nothing in Claude Code's, which omp does
        not read. An omp release that changes the order must fail here, not
        silently in someone's setup."""
        def probe(folder, label):
            write(os.path.join(folder, "zzprobe", "SKILL.md"),
                  f"---\nname: zzprobe\ndescription: probe. Use when probing.\n---\n\nFROM {label}\n")

        probe(os.path.join(self.claude, "skills"), "CLAUDE")  # where CLAUDE_CONFIG_DIR points
        probe(os.path.join(self.home, ".claude", "skills"), "CLAUDE")  # and where it is without one
        self.assertIn("Unknown skill", self.loaded("zzprobe"))
        self.assertIn("Unknown skill", self.loaded("zzprobe", env={"CLAUDE_CONFIG_DIR": None}))
        probe(self.shared, "SHARED")
        self.assertIn("FROM SHARED", self.loaded("zzprobe"))
        plugin = os.path.join(self.home, "probe-plugin")
        # omp reads a plugin's skills folder only when its manifest declares an extension.
        write(os.path.join(plugin, "noop.ts"), "export default function noop(): void {}\n")
        write(os.path.join(plugin, "package.json"), json.dumps({
            "name": "probe-plugin", "version": "0.0.1", "keywords": ["pi-package"],
            "pi": {"extensions": ["./noop.ts"]}}))
        probe(os.path.join(plugin, "skills"), "PLUGIN")
        self.assertEqual(self.run_in("omp", "plugin", "link", plugin)[0], 0)
        self.assertIn("FROM PLUGIN", self.loaded("zzprobe"))
        probe(os.path.join(self.agent, "skills"), "OMP")
        self.assertIn("FROM OMP", self.loaded("zzprobe"))


class LearningState(Sandbox):
    """The skill's script and the session hook must use one folder, outside the repository."""

    SCRIPT = os.path.join(ROOT, "skills", "continual-learning", "continual_learning.py")
    HOOK = os.path.join(ROOT, "extensions", "continual-learning.ts")

    def repo(self, name):
        path = os.path.join(self.home, name)
        os.makedirs(path)
        for command in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", "-C", path, *command], check=True, env={**os.environ, **self.env})
        return path

    def script_folder(self, cwd):
        code, out = self.run_in("python3", self.SCRIPT, "--cwd", cwd, "status")
        self.assertEqual(code, 0, out)
        return os.path.dirname(json.loads(out)["index_file"])

    def stop_session(self, cwd):
        driver = os.path.join(self.home, "stop.ts")
        write(driver, f"""
import hook from {json.dumps(self.HOOK)};
const handlers: Record<string, Function> = {{}};
hook({{ on: (name: string, handler: Function) => {{ handlers[name] = handler; }} }} as any);
const cwd = process.argv[2];
await handlers["session_stop"]({{}}, {{ cwd, sessionManager: {{ getSessionFile: () => undefined, getCwd: () => cwd }} }});
""")
        code, out = self.run_in(BUN, "run", driver, cwd)
        self.assertEqual(code, 0, out)

    def state_folders(self):
        root = os.path.join(self.home, "state", "continual-learning")
        return sorted(os.listdir(root)) if os.path.isdir(root) else []

    def test_script_keeps_nothing_in_the_repository_and_worktrees_share(self):
        repo = self.repo("project")
        worktree = os.path.join(self.home, "project-wt")
        subprocess.run(["git", "-C", repo, "worktree", "add", "-q", worktree, "-b", "side"], check=True,
                       env={**os.environ, **self.env})
        folder = self.script_folder(repo)
        self.assertTrue(folder.startswith(os.path.join(self.home, "state", "continual-learning")))
        self.assertEqual(self.script_folder(worktree), folder)
        code, out = self.run_in("python3", self.SCRIPT, "--cwd", worktree, "begin")
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(os.listdir(repo)), [".git", "AGENTS.md.local"])

    @unittest.skipUnless(BUN, "bun is not installed")
    def test_hook_and_script_agree_on_the_folder(self):
        for name in ("plain", "with space_and.dots ä 日本 😀", "my-app", "my.app"):
            with self.subTest(name=name):
                repo = self.repo(name)
                known = set(self.state_folders())
                self.stop_session(repo)
                written = set(self.state_folders()) - known
                self.assertEqual(written, {os.path.basename(self.script_folder(repo))})
                self.assertEqual(os.listdir(repo), [".git"])
        self.assertEqual(len(self.state_folders()), 4)

    @unittest.skipUnless(BUN, "bun is not installed")
    def test_hook_ignores_sessions_in_temporary_folders(self):
        scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, scratch, True)
        self.stop_session(scratch)
        self.assertEqual(self.state_folders(), [])
        self.assertEqual(os.listdir(scratch), [])

        # Also a temporary worktree of a repository that is not itself temporary.
        repo = self.repo("project")
        worktree = os.path.join(scratch, "worktree")
        subprocess.run(["git", "-C", repo, "worktree", "add", "-q", worktree, "-b", "side"], check=True,
                       env={**os.environ, **self.env})
        self.stop_session(worktree)
        self.assertEqual(self.state_folders(), [])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(BUN, "bun is not installed")
class Reviewer(Sandbox):
    """The extension builds omp's reviewer from the copy omp itself exports."""

    EXTENSION = os.path.join(ROOT, "extensions", "reviewer-runs-code.ts")
    RULE = "Bash read-only: `git diff`, `git log`. NEVER edit files or trigger builds."
    SHIPPED = f"---\nname: reviewer\ndescription: Reviews.\n---\n\nFind bugs.\n\n{RULE}\n"

    def setUp(self):
        super().setUp()
        self.target = os.path.join(self.agent, "agents", "reviewer.md")
        self.shipped = os.path.join(self.home, "shipped.md")
        self.omp = os.path.join(self.home, "omp-with-agents")
        write(self.shipped, self.SHIPPED)
        write(self.omp, f"""#!/bin/sh
case "$1 $2" in
  "config path") echo "$PI_CODING_AGENT_DIR" ;;
  "agents unpack") cp "{self.shipped}" "$4/reviewer.md" ;;
  *) exit 2 ;;
esac
""")
        os.chmod(self.omp, 0o755)

    def update(self, omp=None):
        driver = os.path.join(self.home, "update.ts")
        write(driver, f"""
import {{ updateReviewer }} from {json.dumps(self.EXTENSION)};
console.log(await updateReviewer(process.argv[2]) ?? "");
""")
        code, out = self.run_in(BUN, "run", driver, omp or self.omp)
        self.assertEqual(code, 0, out)
        return out.strip()

    def test_the_rule_is_replaced_and_omps_updates_come_through(self):
        self.assertEqual(self.update(), "")
        first = read(self.target)
        self.assertNotIn("read-only", first)
        self.assertIn("Run code to check what you find", first)
        self.assertIn("Find bugs.", first)
        written = os.stat(self.target).st_mtime_ns
        self.assertEqual(self.update(), "")
        self.assertEqual(os.stat(self.target).st_mtime_ns, written)  # nothing new, nothing written

        write(self.shipped, self.SHIPPED.replace("Find bugs.", "Find worse bugs."))
        self.assertEqual(self.update(), "")
        self.assertIn("Find worse bugs.", read(self.target))
        self.assertEqual(os.listdir(os.path.dirname(self.target)), ["reviewer.md"])

    def test_a_reworded_rule_warns_and_changes_nothing(self):
        write(self.shipped, self.SHIPPED.replace(self.RULE, "Only look."))
        self.assertIn("no longer has the read-only rule", self.update())
        self.assertFalse(os.path.exists(self.target))
        write(self.shipped, self.SHIPPED)
        self.update()
        before = read(self.target)
        write(self.shipped, self.SHIPPED.replace(self.RULE, "Only look."))
        self.assertIn("last generated reviewer stays in use", self.update().replace("The last", "last"))
        self.assertEqual(read(self.target), before)

    def test_a_reviewer_of_the_users_own_is_never_touched(self):
        write(self.target, "---\nname: reviewer\ndescription: mine\n---\n")
        self.assertEqual(self.update(), "")
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.uninstall()[0], 0)
        self.assertEqual(read(self.target), "---\nname: reviewer\ndescription: mine\n---\n")

    def test_uninstall_deletes_the_generated_reviewer(self):
        self.assertEqual(self.install()[0], 0)
        self.update()
        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.dirname(self.target)))

    @unittest.skipUnless(REAL_OMP, "omp is not installed")
    def test_the_installed_omp_still_ships_the_rule(self):
        """An omp release that rewords it must fail here, not only warn in a session."""
        self.assertEqual(self.update(REAL_OMP), "")
        text = read(self.target)
        self.assertIn("Run code to check what you find", text)
        self.assertNotIn("trigger builds", text)
