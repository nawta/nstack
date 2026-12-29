import copy
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from nstack import registry
from tests.writing_fixtures import ROOT, WritingCase


def with_another_skill():
    """The registry after someone adds one more skill as docs/development.md describes."""
    data = {name: copy.deepcopy(registry.load(name)) for name in ("skills", "capabilities", "upstreams")}
    hosts = {host: {"install": "npx skills add someone/example-skill", "invocation": f"{sign}example-skill",
                    "locations": [{"scope": scope, "path": f"{folder}/skills/example-skill", "source": "host"} for scope in ("user", "project")]}
             for host, sign, folder in (("claude", "/", ".claude"), ("codex", "$", ".agents"), ("cursor", "/", ".cursor"))}
    data["upstreams"]["example-skill"] = {"provider": "wstack", "repo": "https://example.com/example-skill", "pinned_commit": "0" * 40, "license": "MIT", "skill_path": "skills/example-skill/SKILL.md", "hosts": hosts}
    entry = copy.deepcopy(next(x for x in data["skills"] if x["id"] == "wstack.humanizer"))
    entry.update(id="wstack.example-skill", upstream="example-skill", upstream_path="skills/example-skill/SKILL.md", needs=["skills/example-skill/references/words.md"])
    data["skills"].append(entry)
    data["capabilities"]["prose_polish"]["owners"].append(entry["id"])
    return data


class AnotherSkillTests(WritingCase):
    """Adding a writing skill takes edits to registry/ and a row in docs/compatibility.md."""

    def asked(self, kind="prose-polish", **changes):
        return self.plan(kind, language="en", use=["example-skill"], **changes)

    def test_a_registry_edit_is_enough_to_plan_with_it(self):
        with patch.object(registry, "load", side_effect=with_another_skill().__getitem__):
            self.assertTrue(registry.validate()["valid"])
            self.assertEqual(self.asked()["missing_skills"][0]["skill"], "example-skill")
            self.install("example-skill")
            step = self.step(self.asked(), "polish")
            self.assertEqual((step["owner"], step["status"]), ("wstack.example-skill", "available"))
            self.assertTrue(step["invoke"].startswith("/example-skill "))
            self.assertEqual(self.step(self.asked("paper-draft", polish="edit"), "polish")["owner"], "wstack.example-skill")
            (self.home / ".claude/skills/example-skill/references/words.md").unlink()
            self.assertEqual(self.asked()["missing_skills"][0]["missing_files"], ["skills/example-skill/references/words.md"])

    def test_the_tests_that_read_the_whole_registry_accept_it(self):
        repo = self.root / "repo"
        shutil.copytree(ROOT, repo, ignore=shutil.ignore_patterns(".git", "__pycache__", "logs"))
        for name, content in with_another_skill().items():
            (repo / f"registry/{name}.json").write_text(json.dumps(content))
        matrix = repo / "docs/compatibility.md"
        row = "| wstack.humanizer | available | available | available | unsupported |\n"
        self.assertIn(row, matrix.read_text())
        matrix.write_text(matrix.read_text().replace(row, row + row.replace("humanizer", "example-skill")))
        env = {name: value for name, value in os.environ.items() if not name.startswith("NSTACK_")}
        ran = subprocess.run([sys.executable, "-m", "unittest", "tests.test_upstream_paths", "tests.test_writing_detection", "tests.test_docs_matrix"], cwd=repo, env=env, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
