import json
import os
import subprocess
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class UpstreamPathTests(unittest.TestCase):
    def test_pinned_checkout_paths(self):
        gstack=os.environ.get("NSTACK_UPSTREAM_GSTACK")
        pstack=os.environ.get("NSTACK_UPSTREAM_PSTACK")
        if not gstack and not pstack:self.skipTest("Set NSTACK_UPSTREAM_GSTACK or NSTACK_UPSTREAM_PSTACK")
        entries=json.loads((ROOT/"registry/skills.json").read_text())
        pins=json.loads((ROOT/"registry/upstreams.json").read_text())
        for provider, checkout in (("gstack",gstack),("pstack",pstack)):
            if not checkout: continue
            probe=subprocess.run(["git","-C",checkout,"rev-parse","--show-toplevel"],capture_output=True,text=True)
            if probe.returncode or Path(probe.stdout.strip()).resolve()!=Path(checkout).resolve():
                print(f"Skipping HEAD pin check for {provider}: directory is not a git repository")
                continue
            head=subprocess.run(["git","-C",checkout,"rev-parse","HEAD"],capture_output=True,text=True,check=True).stdout.strip()
            self.assertEqual(head,pins[provider]["pinned_commit"],provider)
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
