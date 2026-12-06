import json
import os
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class UpstreamPathTests(unittest.TestCase):
    def test_pinned_checkout_paths(self):
        gstack=os.environ.get("NSTACK_UPSTREAM_GSTACK")
        pstack=os.environ.get("NSTACK_UPSTREAM_PSTACK")
        if not gstack and not pstack:self.skipTest("Set NSTACK_UPSTREAM_GSTACK or NSTACK_UPSTREAM_PSTACK")
        entries=json.loads((ROOT/"registry/skills.json").read_text())
        for item in entries:
            path=item["upstream_path"]
            if not path:continue
            if item["provider"]=="gstack" and gstack:
                self.assertTrue((Path(gstack)/path).is_file(),item["id"])
            if item["provider"]=="pstack" and pstack:
                self.assertTrue((Path(pstack)/path).is_file(),item["id"])
                if item["kind"]=="playbook":
                    mirror=Path(pstack)/"harness/pstack/claude-code/skills/poteto-mode/playbooks"/Path(path).name
                    self.assertTrue(mirror.is_file(),item["id"])


if __name__=="__main__":unittest.main()
