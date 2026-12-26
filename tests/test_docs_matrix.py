import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MatrixTests(unittest.TestCase):
    def test_registry_rows(self):
        entries = {x["id"]: x["status"] for x in json.loads((ROOT / "registry/skills.json").read_text())}
        rows = {}
        for line in (ROOT / "docs/compatibility.md").read_text().splitlines():
            cells = [x.strip() for x in line.strip("|").split("|")]
            if line.startswith("| ") and "." in cells[0]:
                self.assertNotIn(cells[0], rows)
                rows[cells[0]] = dict(zip(("claude", "codex", "cursor"), cells[1:4]))
        self.assertEqual(set(rows), set(entries))
        for name, status in entries.items():
            with self.subTest(entry=name):
                self.assertEqual(rows[name], status)


if __name__ == "__main__": unittest.main()
