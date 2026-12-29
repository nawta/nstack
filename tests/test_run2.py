import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import config, registry, router, state
from nstack.adapters import gbrain, gstack, hosts, pstack
from nstack import install

ROOT = Path(__file__).resolve().parents[1]


def tree(root):
    result = {}
    for path in Path(root).rglob("*"):
        if path.is_file():
            result[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


class Run2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.home.mkdir(); self.project.mkdir()
        env = patch.dict(os.environ, {"NSTACK_HOME_OVERRIDE": str(self.home), "NSTACK_STATE_ROOT": str(self.root / "state"), "NSTACK_GBRAIN_BIN": str(self.root / "missing-gbrain")})
        env.start(); self.addCleanup(env.stop)

    def fake_gbrain(self):
        script, program = self.root / "gbrain", self.root / "gbrain.py"
        # A `#!` line cannot hold the path of an interpreter that has a space in it.
        script.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(program))} "$@"\n')
        program.write_text("import json,os,sys\nfrom pathlib import Path\nwith Path(os.environ['FAKE_GBRAIN_LOG']).open('a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')\ntool=sys.argv[2]\nif tool=='search': print(json.dumps({'results':[{'slug':'findings/demo/x','title':'X','snippet':'a'*400}]}))\nelif tool=='get_page':\n if os.environ.get('FAKE_PAGE_EXISTS')=='1': print(json.dumps({'slug':json.loads(sys.argv[3])['slug'],'revision':'rev1'}))\n else:\n  print(json.dumps({'error':{'code':'page_not_found'}})); sys.exit(1)\nelse: print(json.dumps({'revision':'rev2'}))\n")
        script.chmod(0o755)
        os.environ["NSTACK_GBRAIN_BIN"] = str(script)
        os.environ["FAKE_GBRAIN_LOG"] = str(self.root / "calls.jsonl")
        return script

    def task(self):
        plan = router.build_plan("Fix a bug", availability={"providers": {"gstack": False, "pstack": False, "gbrain": True, "builtin": True, "rstack": True}}, overrides={"type": "bug-fix", "state_root": self.root / "state"})
        return state.create(plan, "Fix a bug", root=self.root / "state")["task_id"]

    def test_availability_layouts(self):
        claude = self.home / ".claude/skills/gstack"
        (claude / "review").mkdir(parents=True)
        (claude / "SKILL.md").write_text("router")
        (claude / "review/SKILL.md").write_text("review")
        codex = self.home / ".codex/skills/gstack-review"
        codex.mkdir(parents=True); (codex / "SKILL.md").write_text("review")
        plugin = self.home / ".claude/plugins/cache/cursor-plugins/pstack/0.15.51/skills/poteto-mode"
        (plugin / "playbooks").mkdir(parents=True)
        (plugin / "SKILL.md").write_text("pstack")
        (plugin / "playbooks/feature.md").write_text("playbook")
        a = registry.detect_availability(self.home, self.project, "claude")
        self.assertTrue(a["gstack"]["skills"]["gstack.review"])
        self.assertTrue(a["pstack"]["installed"])
        self.assertTrue(Path(a["paths"]["pstack.playbook.feature"]).is_absolute())
        b = registry.detect_availability(self.home, self.project, "codex")
        self.assertTrue(b["providers"]["gstack"])
        self.assertTrue(b["gstack"]["skills"]["gstack.review"])
        self.assertFalse(b["providers"]["pstack"])
        mirror = self.project / ".agents/skills/poteto-mode"
        mirror.mkdir(parents=True); (mirror / "SKILL.md").write_text("mirror")
        self.assertTrue(registry.detect_availability(self.home, self.project, "codex")["pstack"]["unofficial_mirror_detected"])

    def test_host_and_pstack_rendering(self):
        self.assertEqual(hosts.HOSTS["codex"]["project_skill_dir"], ".agents/skills")
        self.assertEqual(gstack.invoke(registry.by_id("gstack.review"), "codex"), "$review")
        with self.assertRaises(ValueError): gstack.invoke(registry.by_id("gstack.router"), "claude")
        entry = registry.by_id("pstack.playbook.feature")
        result = pstack.render(entry, "claude", {"poteto_mode": "/tmp/poteto/SKILL.md", entry["id"]: "/tmp/poteto/playbooks/feature.md"}, ("push",))
        self.assertIn("/tmp/poteto/playbooks/feature.md", result["invoke"])
        self.assertIn("Stop before push", result["brief"])
        self.assertEqual(pstack.render(entry, "codex", {})["status"], "degraded")

    def test_memory_recall_and_secret_guard(self):
        self.fake_gbrain()
        task = self.task()
        cfg = config.load(root=self.root / "state")
        cfg["memory"]["project"] = "demo"
        result = gbrain.recall("query", 3, task, cfg)
        self.assertEqual(len(result["results"][0]["snippet"]), 300)
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(json.loads(calls[0][2])["where"], {"project": "demo"})
        self.assertEqual(len(state.get(task)["memory_recalls"]), 1)
        for secret in ("sk-ant-xyz", "sk-" + "A"*25, "ghp_abc", "github_pat_abc", "AKIA" + "A"*16, "xoxb-123", "-----BEGIN RSA PRIVATE KEY-----", "password: secret", "api_key=12345678", "Bearer abc", "person@example.com"):
            with self.subTest(secret=secret[:3]):
                rejected = gbrain.propose(task, "finding", "Title", secret, "test")
                self.assertFalse(rejected["accepted"])
                self.assertNotIn(secret, json.dumps(rejected))

    def test_the_stand_in_starts_with_an_interpreter_whose_path_has_a_space(self):
        python = self.root / "with a space" / "python"
        python.parent.mkdir(); python.symlink_to(Path(sys.executable).resolve())
        with patch.object(sys, "executable", str(python)): self.fake_gbrain()
        self.assertEqual(gbrain.recall("query", 3, self.task(), config.load(root=self.root / "state"))["results"][0]["title"], "X")

    def test_memory_approval_commit_update(self):
        self.fake_gbrain(); task = self.task()
        item = gbrain.propose(task, "finding", "Useful Result", "Evidence", "test", "tool_output")["candidate"]
        self.assertIn("approval", gbrain.commit(task, item["id"])["reason"])
        gbrain.approve(task, item["id"], "user")
        success = gbrain.commit(task, item["id"])
        self.assertTrue(success["available"])
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(json.loads(calls[-1][2])["content_origin"], "tool_output")
        second = gbrain.propose(task, "finding", "Useful Result", "Updated", "test")["candidate"]
        gbrain.approve(task, second["id"], "user")
        os.environ["FAKE_PAGE_EXISTS"] = "1"
        self.addCleanup(os.environ.pop, "FAKE_PAGE_EXISTS", None)
        self.assertIn("--update", gbrain.commit(task, second["id"])["reason"])
        updated = gbrain.commit(task, second["id"], True, "new evidence")
        self.assertTrue(updated["available"])
        calls = [json.loads(x) for x in (self.root / "calls.jsonl").read_text().splitlines()]
        self.assertEqual(json.loads(calls[-1][2])["expected_revision"], "rev1")

    def test_missing_gbrain_and_optional_steps(self):
        self.assertFalse(gbrain.health()["available"])
        process = subprocess.run([sys.executable, str(ROOT / "bin/nstack"), "memory", "status", "--json"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(process.returncode, 0)
        availability = registry.detect_availability(self.home, self.project, "claude")
        plan = router.build_plan("Research this", "research", availability, "claude", {"type": "research", "state_root": self.root / "state"})
        self.assertEqual(next(s for s in plan["steps"] if s["id"] == "recall")["status"], "skipped")
        self.assertEqual(next(s for s in plan["steps"] if s["id"] == "retro")["owner"], "builtin.investigate")
        self.assertEqual(next(s for s in plan["steps"] if s["id"] == "memory_save")["reason"], "gbrain unavailable (optional)")
        self.assertEqual(next(s for s in plan["steps"] if s["id"] == "memory_save")["status"], "skipped")

    def test_installer_roundtrip_dry_run_and_settings(self):
        settings = ["CLAUDE.md", "AGENTS.md", ".claude/settings.json", ".claude.json", ".codex/config.toml"]
        for name in settings:
            path = self.home / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b"unchanged\n")
        prior = tree(self.home)
        planned = install.install("both", "user", self.home, dry_run=True)
        self.assertGreater(planned["changes"], 0)
        self.assertEqual(tree(self.home), prior)
        first = install.install("both", "user", self.home)
        self.assertGreater(first["changes"], 0)
        self.assertEqual(install.install("both", "user", self.home)["changes"], 0)
        install.uninstall("both", "user", self.home)
        self.assertEqual(tree(self.home), prior)

    def test_backup_and_rollback(self):
        target = self.home / ".claude/skills/nstack/SKILL.md"
        target.parent.mkdir(parents=True); target.write_text("user file")
        prior = tree(self.home)
        install.install("claude", "user", self.home)
        self.assertIn("nstack-managed", target.read_text())
        install.uninstall("claude", "user", self.home)
        self.assertEqual(tree(self.home), prior)
        original = Path.write_text
        def fail(path, *args, **kwargs):
            if str(path).endswith("research-hillclimb/SKILL.md"):
                raise OSError("simulated write failure")
            return original(path, *args, **kwargs)
        with patch.object(Path, "write_text", fail):
            with self.assertRaises(OSError): install.install("claude", "user", self.home)
        self.assertEqual(tree(self.home), prior)

    def test_project_install_cli_doctor_uninstall(self):
        env = os.environ.copy(); env["PYTHONDONTWRITEBYTECODE"] = "1"
        base = [sys.executable, str(ROOT / "bin/nstack")]
        flags = ["--host", "both", "--scope", "project", "--project-dir", str(self.project), "--home", str(self.home), "--json"]
        installed = subprocess.run(base + ["install"] + flags, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        doctor = subprocess.run(base + ["doctor", "--project-dir", str(self.project), "--home", str(self.home), "--json"], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertEqual(len(json.loads(doctor.stdout)["installed_nstack_skills"]), 1)
        removed = subprocess.run(base + ["uninstall"] + flags, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(tree(self.project), {})


if __name__ == "__main__": unittest.main()
