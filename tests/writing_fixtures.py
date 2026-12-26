"""Fake writing-skill installs in a temporary home, shared by the WStack tests."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import registry

ROOT = Path(__file__).resolve().parents[1]
WRITING = ("paper-writing", "yomiyasu", "humanizer", "humanizer_academic")


def put_skill(folder, name, upstream=None):
    """Write the files the registry points to, as an installer would lay them out under `folder`."""
    pin = json.loads((ROOT / "registry/upstreams.json").read_text())[upstream or name]
    inside = Path(pin["skill_path"]).parent
    for entry in registry.query(provider="wstack"):
        if entry["upstream"] == (upstream or name):
            target = Path(folder) / Path(entry["upstream_path"]).relative_to(inside)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("fake\n")
    (Path(folder) / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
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
            put_skill(self.home / {"claude": ".claude", "codex": ".agents", "cursor": ".cursor"}[host] / "skills" / name, name)

    def detect(self, host="claude"):
        return registry.detect_availability(self.home, self.project, host)
