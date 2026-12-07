import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MatrixTests(unittest.TestCase):
    def test_registry_rows(self):
        lines = (ROOT / "docs/compatibility.md").read_text().splitlines()
        rows = {}
        for line in lines:
            if line.startswith("| gstack.") or line.startswith("| pstack."):
                cells = [x.strip() for x in line.strip("|").split("|")]
                rows[cells[0]] = dict(zip(("claude", "codex", "cursor"), cells[1:4]))
        entries = [x for x in json.loads((ROOT / "registry/skills.json").read_text()) if x["provider"] in ("gstack", "pstack")]
        self.assertEqual(set(rows), {x["id"] for x in entries})
        for entry in entries:
            with self.subTest(entry=entry["id"]):
                self.assertEqual(rows[entry["id"]], entry["status"])


if __name__ == "__main__": unittest.main()
