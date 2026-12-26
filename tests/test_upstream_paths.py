"""Check registry paths against upstream checkouts named by NSTACK_UPSTREAM_<NAME>.

scripts/check_upstreams.sh uses `--list` for the upstream names and `--variable NAME` for the variable.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = json.loads((ROOT / "registry/skills.json").read_text())
PINS = json.loads((ROOT / "registry/upstreams.json").read_text())


def upstream_of(entry):
    return entry.get("upstream", entry["provider"])


def variable(name):
    return "NSTACK_UPSTREAM_" + name.upper().replace("-", "_")


NAMES = list(dict.fromkeys(upstream_of(x) for x in ENTRIES if x["upstream_path"]))


def problems(name, checkout):
    """Return what is wrong with a checkout: its commit, a registry path, or the name of its skill."""
    checkout, found = Path(checkout), []

    def git(*args):
        return subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True).stdout.strip()

    top = git("rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != checkout.resolve():
        print(f"Skipping HEAD pin check for {name}: directory is not a git repository")
    elif git("rev-parse", "HEAD") != PINS[name]["pinned_commit"]:
        found.append(f"{name}: not at the pinned commit")
    for entry in ENTRIES:
        path = entry["upstream_path"]
        if upstream_of(entry) != name or not path:
            continue
        if not (checkout / path).is_file():
            found.append(f"{entry['id']}: no {path}")
        mirror = Path("harness/pstack/claude-code/skills/poteto-mode/playbooks", Path(path).name)
        if name == "pstack" and entry["kind"] == "playbook" and not (checkout / mirror).is_file():
            found.append(f"{entry['id']}: no {mirror}")
    skill = PINS[name].get("skill_path")
    if skill:
        text = (checkout / skill).read_text() if (checkout / skill).is_file() else ""
        if not re.search(rf"^name: {re.escape(name)}$", text, re.M):
            found.append(f"{name}: {skill} does not define a skill with this name")
    return found


class UpstreamPathTests(unittest.TestCase):
    def test_pinned_checkout_paths(self):
        checkouts = {name: os.environ[variable(name)] for name in NAMES if os.environ.get(variable(name))}
        if not checkouts:
            self.skipTest("Set one of " + ", ".join(map(variable, NAMES)))
        for name, checkout in checkouts.items():
            with self.subTest(upstream=name):
                self.assertEqual(problems(name, checkout), [])


class WritingUpstreamCheckTests(unittest.TestCase):
    """The check itself, run on fake checkouts, so that it is covered without the network."""

    WRITING = ("paper-writing", "yomiyasu", "humanizer", "humanizer_academic")

    def checkout(self, name):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for path in {x["upstream_path"] for x in ENTRIES if upstream_of(x) == name} | {PINS[name]["skill_path"]}:
            target = Path(temp.name, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"---\nname: {name}\n---\n")
        return Path(temp.name)

    def problems(self, name, root):
        with contextlib.redirect_stdout(io.StringIO()):
            return problems(name, root)

    def test_the_four_writing_upstreams_are_listed(self):
        listed = subprocess.run([sys.executable, "-m", "tests.test_upstream_paths", "--list"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(listed), sorted(("gstack", "pstack", *self.WRITING)))

    def test_complete_checkout_passes_and_defects_are_reported(self):
        for name in self.WRITING:
            with self.subTest(upstream=name):
                root = self.checkout(name)
                self.assertEqual(self.problems(name, root), [])
                subprocess.run(["git", "init", "-q", str(root)], check=True)
                self.assertEqual(self.problems(name, root), [f"{name}: not at the pinned commit"])
                (root / PINS[name]["skill_path"]).write_text("---\nname: renamed\n---\n")
                self.assertTrue(any("does not define a skill" in x for x in self.problems(name, root)))

    def test_missing_script_is_reported(self):
        root = self.checkout("paper-writing")
        (root / "skills/paper-writing/scripts/layout.py").unlink()
        self.assertEqual(self.problems("paper-writing", root), ["wstack.paper-writing.layout: no skills/paper-writing/scripts/layout.py"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--list"]:
        print("\n".join(NAMES))
    elif sys.argv[1:2] == ["--variable"]:
        print(variable(sys.argv[2]))
    else:
        unittest.main()
