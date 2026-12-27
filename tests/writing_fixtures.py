"""Readings, and fake writing-skill installs in a temporary home, shared by the WStack tests."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import cli, registry, router, state

ROOT = Path(__file__).resolve().parents[1]
WRITING = ("paper-writing", "yomiyasu", "humanizer", "humanizer_academic", "figures4papers")
# The skill whose folder and SKILL.md have another name than its repository.
CALLED = {"figures4papers": "scientific-figure-making"}
# The fields that differ between the types and take one value, each with the value that changes the least.
LEAST = {
    "paper-draft": {"text": "propose", "polish": "none", "figures": "none", "layout": "no", "language": "other", "stage": "draft"},
    "paper-improve": {"text": "propose", "layout": "no", "stage": "draft"},
    "paper-review": {"layout": "no", "compare": "no", "session": "no", "stage": "submit"},
    "paper-figures": {"figures": "none", "stage": "draft"},
    "paper-revision": {"manuscript": "none", "figures": "none", "reply": "none", "stage": "draft"},
    "paper-plan": {"text": "propose", "stage": "plan"},
    "prose-polish": {"text": "propose", "document": "other", "language": "other", "stage": "draft"},
}


# The types whose reading names the reviewers of a panel.
PANELS = ("paper-improve", "paper-review")


def least(kind, use=(), refuse=(), **changes):
    """A complete reading that allows nothing except what `changes` says."""
    panel = {"panel": []} if kind in PANELS else {}
    ruled_out = {} if kind == "paper-review" else {"ruled_out": []}
    return {"target": "the text", **LEAST[kind], **panel, "skills": {"use": list(use), "refuse": refuse if refuse == "all" else list(refuse)}, "limits": [], **ruled_out, "not_limits": [], **changes}


def put_skill(folder, name):
    """Write the files that the upstream has at the pin, as an installer would lay them out under `folder`.

    The list was recorded from the pinned checkout, so it does not depend on the paths in the registry. A skill
    without a recorded list gets the files that its registry entries name.
    """
    recorded = json.loads((ROOT / "tests/fixtures/upstream_files.json").read_text()).get(name)
    pin = registry.load("upstreams")[name]
    inside = Path(pin["skill_path"]).parent
    files = recorded or [*pin.get("mode_files", []), *(path for entry in registry.query(provider="wstack") if entry["upstream"] == name for path in (entry["upstream_path"], *entry.get("needs", [])))]
    for path in files:
        target = Path(folder) / Path(path).relative_to(inside)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fake\n")
    (Path(folder) / "SKILL.md").write_text(f"---\nname: {CALLED.get(name, name)}\n---\nfake\n")
    return Path(folder)


class WritingCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home, self.project, self.state = self.root / "home", self.root / "paper", self.root / "state"
        for folder in (self.home, self.project, self.state):
            folder.mkdir()
        env = patch.dict(os.environ, {"NSTACK_HOME_OVERRIDE": str(self.home), "NSTACK_STATE_ROOT": str(self.state), "NSTACK_GBRAIN_BIN": str(self.root / "no-gbrain")})
        env.start()
        self.addCleanup(env.stop)

    def install(self, *names, host="claude"):
        for name in names:
            put_skill(self.home / {"claude": ".claude", "codex": ".agents", "cursor": ".cursor"}[host] / "skills" / CALLED.get(name, name), name)

    def detect(self, host="claude"):
        found = registry.detect_availability(self.home, self.project, host)
        # Whether this Python has PyMuPDF must not change what a test sees.
        found["wstack"]["python_modules"] = {"pymupdf": True}
        return found

    def plan(self, kind, request="the request", host="claude", profile=None, found=None, **changes):
        """The plan for a reading with these changes. `found` saves the time to look for the skills again."""
        return router.build_plan(request, profile, found or self.detect(host), host, {"type": kind, "reading": least(kind, **changes), "state_root": self.state})

    def step(self, plan, name):
        return next(step for step in plan["steps"] if step["id"] == name)

    def saved(self, task, name):
        return next(step for step in state.get(task)["selected_skills"] if step["id"] == name)

    def active(self, plan):
        return {step["id"]: step for step in plan["steps"] if step["status"] != "skipped"}

    def unsynced(self):
        """A disk that takes a line of the log of any task and then fails to sync it."""
        sync = os.fsync

        def fsync(handle):
            if any(os.path.samestat(os.fstat(handle), log.stat()) for log in self.state.glob("tasks/*/events.jsonl")):
                raise OSError("disk full")
            sync(handle)

        return patch.object(os, "fsync", fsync)

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as errors:
            code = cli.main(list(args))
        return code, out.getvalue(), errors.getvalue()
