import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import cli, install, policy, registry, research, router, state
from nstack.adapters import gbrain

ROOT = Path(__file__).resolve().parents[1]


def confirm_worker(task, queue, barrier):
    try:
        barrier.wait()
        research.confirm(task, 1.0)
        queue.put("ok")
    except research.ResearchError:
        queue.put("duplicate")


def refreeze_worker(task, queue, barrier):
    try:
        barrier.wait()
        research.freeze(task, refreeze=True, reason="new evaluator")
        queue.put("refrozen")
    except Exception as error:
        queue.put(type(error).__name__)


def child_worker(root, parent, plan, queue):
    try:
        state.create_child(plan, "child", parent, "work", root)
        queue.put("ok")
    except policy.PolicyConflict:
        queue.put("refused")


class FixTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {"NSTACK_STATE_ROOT": str(self.root / "state"), "NSTACK_HOME_OVERRIDE": str(self.root / "home")})
        env.start(); self.addCleanup(env.stop)
        self.plan = {"task_type": "feature", "profile": "engineering", "host": "claude", "steps": [
            {"id": "work", "status": "available", "capability": "implementation", "requires": []},
            {"id": "verify", "status": "available", "capability": "verification", "requires": ["work"]},
            {"id": "review", "status": "available", "capability": "independent_review", "requires": ["verify"]}]}

    def task(self):
        return state.create(self.plan, "task")["task_id"]

    def test_c1_edited_install_is_retained(self):
        home = self.root / "home"; home.mkdir()
        install.install("claude", "user", home)
        path = home.resolve() / ".claude/skills/nstack/SKILL.md"
        manifest = json.loads((home / ".nstack/install-manifest.json").read_text())
        self.assertEqual(len(manifest["hashes"][str(path)]), 64)
        path.write_text(path.read_text() + "\nuser edit\n")
        result = install.uninstall("claude", "user", home)
        self.assertTrue(path.exists())
        self.assertTrue(any("Edited file retained" in x for x in result["warnings"]))
        self.assertTrue(path.read_text().endswith("user edit\n"))

    def test_w1_reinstall_restores_original_backup(self):
        home = self.root / "home"; home.mkdir()
        path = home / ".claude/skills/nstack/SKILL.md"
        path.parent.mkdir(parents=True); path.write_text("original user file")
        install.install("claude", "user", home)
        original = install._render
        with patch.object(install, "_render") as render:
            render.side_effect = lambda source, host: original(source, host) + "\nupdated version\n"
            install.install("claude", "user", home)
        install.uninstall("claude", "user", home)
        self.assertEqual(path.read_text(), "original user file")

    def test_w1_unresolved_restore_keeps_manifest(self):
        home = self.root / "home"; home.mkdir()
        path = home / ".claude/skills/nstack/SKILL.md"
        path.parent.mkdir(parents=True); path.write_text("original user file")
        install.install("claude", "user", home)
        path.write_text(path.read_text() + "\nuser edit\n")
        result = install.uninstall("claude", "user", home)
        self.assertTrue(any("Backup retained" in x for x in result["warnings"]))
        manifest = json.loads((home / ".nstack/install-manifest.json").read_text())
        self.assertTrue(manifest["original_backups"])

    def test_c2_json_assignment_and_recall_redaction(self):
        for text in ('{"password":"HIDDEN123"}', 'api_key=HIDDEN123', '"token": "HIDDEN123"', 'secret: HIDDEN123', 'authorization=HIDDEN123', '"secret": "HIDDEN123 with spaces"'):
            self.assertIsNotNone(gbrain.scan(text))
            self.assertNotIn("HIDDEN123", gbrain.redact(text))
        task = self.task()
        with patch.object(gbrain, "call", return_value={"available": True, "data": {"results": [{"slug": "x", "title": '"token":"HIDDEN123"', "snippet": "api_key=HIDDEN123"}]}}):
            result = gbrain.recall("x", task=task)
        self.assertNotIn("HIDDEN123", json.dumps(result))
        self.assertNotIn("HIDDEN123", json.dumps(state.get(task)["memory_recalls"]))
        with patch("sys.stdout", new_callable=__import__("io").StringIO) as out:
            cli._emit({"secret": "api_key=HIDDEN123"}, True)
        self.assertNotIn("HIDDEN123", out.getvalue())

    def test_c3_concurrent_confirm_one_result(self):
        task = self.task(); folder = research.directory(task); folder.mkdir(parents=True)
        (folder / "experiment.toml").write_text('question="q"\nhypotheses=["h"]\nbaselines=["b"]\nstop_rule="s"\n[metric]\nname="m"\ndirection="maximize"\ndefinition="d"\n[splits]\ntrain="a"\ndev="b"\ntest="c"\ntest_locked=true\n[statistics]\ntest=""\nalpha=0.05\ncorrection=""\nmin_effect=""\npower_note=""\n[budget]\ngpu_hours=0\nmax_trials=2\nwall_minutes=2\n[evaluator]\nfiles=[]\n')
        # A valid freeze without invoking the external evaluator.
        (folder / "freeze.json").write_text(json.dumps({"generation": 1, "files": {}}))
        state.approve(task, "final_test_set", "user")
        queue = multiprocessing.Queue()
        barrier = multiprocessing.Barrier(2, timeout=3)
        workers = [multiprocessing.Process(target=confirm_worker, args=(task, queue, barrier)) for _ in range(2)]
        for worker in workers: worker.start()
        for worker in workers: worker.join(5); self.assertEqual(worker.exitcode, 0)
        self.assertEqual(sorted(queue.get() for _ in workers), ["duplicate", "ok"])
        self.assertEqual(sum(x["split"] == "test" for x in state.get(task)["experiment_results"]), 1)

    def test_run5_confirm_and_refreeze_are_serialized(self):
        task = self.task(); folder = research.directory(task); folder.mkdir(parents=True)
        (folder / "experiment.toml").write_text('question="q"\nhypotheses=["h"]\nbaselines=["b"]\nstop_rule="s"\n[metric]\nname="m"\ndirection="maximize"\ndefinition="d"\n[splits]\ntrain="a"\ndev="b"\ntest="c"\ntest_locked=true\n[statistics]\ntest=""\nalpha=0.05\ncorrection=""\nmin_effect=""\npower_note=""\n[budget]\ngpu_hours=0\nmax_trials=2\nwall_minutes=2\n[evaluator]\nfiles=["nstack/research.py"]\n')
        (folder / "freeze.json").write_text(json.dumps({"generation": 1, "files": {}}))
        state.approve(task, "final_test_set", "user")
        queue = multiprocessing.Queue(); barrier = multiprocessing.Barrier(2, timeout=5)
        workers = [multiprocessing.Process(target=confirm_worker, args=(task, queue, barrier)),
                   multiprocessing.Process(target=refreeze_worker, args=(task, queue, barrier))]
        for worker in workers: worker.start()
        for worker in workers: worker.join(10); self.assertEqual(worker.exitcode, 0)
        self.assertEqual(sorted(queue.get() for _ in workers), ["ok", "refrozen"])
        rows = [json.loads(line) for line in (folder / "trials.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows, state.get(task)["experiment_results"])
        self.assertEqual(json.loads((folder / "freeze.json").read_text())["generation"], 2)

    def test_w2_conditional_memory_brief(self):
        self.assertTrue(registry.validate()["valid"])
        self.assertTrue(registry.by_id("gstack.review")["side_effects"]["writes_memory_conditional"])
        availability = {"providers": {"gstack": True, "pstack": False, "gbrain": True, "builtin": True, "rstack": True}}
        plan = router.build_plan("Review my diff", availability=availability, overrides={"type": "review-only", "state_root": self.root})
        self.assertTrue(any("If this skill offers to save to GBrain, decline" in x["brief"] for x in plan["steps"]))
        self.assertTrue(any("conditionally" in str(x) for x in plan["warnings"]))
        self.assertFalse(policy.check_conflicts(plan))

    def test_w3_child_reservation_is_atomic(self):
        parent = self.task(); queue = multiprocessing.Queue()
        workers = [multiprocessing.Process(target=child_worker, args=(str(self.root / "state"), parent, self.plan, queue)) for _ in range(2)]
        for worker in workers: worker.start()
        for worker in workers: worker.join(5); self.assertEqual(worker.exitcode, 0)
        self.assertEqual(sorted(queue.get() for _ in workers), ["ok", "refused"])
        child = next(x for x in state.list_tasks() if x["task_id"] != parent)
        state.mutate(child["task_id"], lambda s: s.update(status="blocked"))
        with self.assertRaisesRegex(policy.PolicyConflict, "nstack close"):
            state.create_child(self.plan, "third", parent, "work")

    def test_w4_project_dir_and_missing_playbook(self):
        with patch.object(registry, "detect_availability", return_value={"providers": {"gstack": False, "pstack": False, "gbrain": False, "builtin": True, "rstack": True}}) as detect:
            router.build_plan("Fix a bug", overrides={"type": "bug-fix", "state_root": self.root})
        self.assertEqual(detect.call_args.kwargs["project_dir"], ROOT)
        home = self.root / "home"; plugin = home / ".claude/plugins/cache/pstack/1/skills/poteto-mode"
        plugin.mkdir(parents=True); (plugin / "SKILL.md").write_text("x")
        with patch.object(gbrain, "health", return_value={"available": False}):
            found = registry.detect_availability(home, self.root, "claude")
        self.assertNotIn("pstack.playbook.feature", found["paths"])
        plan = router.build_plan("Implement feature", availability=found, overrides={"type": "feature", "state_root": self.root})
        self.assertFalse(any(s["owner"] == "pstack.playbook.feature" for s in plan["steps"]))
        playbook = plugin / "playbooks/feature.md"; playbook.parent.mkdir(); playbook.write_text("feature")
        with patch.object(gbrain, "health", return_value={"available": False}):
            found = registry.detect_availability(home, self.root, "claude")
        self.assertEqual(found["paths"]["pstack.playbook.feature"], str(playbook.resolve()))

    def test_w5_summary_generation(self):
        task = self.task(); folder = research.directory(task); folder.mkdir(parents=True)
        (folder / "experiment.toml").write_text('hypotheses=[]\n[metric]\ndirection="maximize"\n')
        (folder / "freeze.json").write_text(json.dumps({"generation": 2, "files": {}}))
        state.mutate(task, lambda s: s["experiment_results"].extend([{"freeze_generation": 1, "split": "test", "phase": "confirmatory", "status": "keep", "hypothesis": None, "metric": 100}, {"freeze_generation": 2, "split": "test", "phase": "confirmatory", "status": "keep", "hypothesis": None, "metric": .8}]))
        self.assertEqual(research.summary(task)["freeze_generation"], 2)
        self.assertTrue(research.summary(task)["test_result_exists"])
        self.assertEqual(research.summary(task, True)["generations"]["1"]["freeze_generation"], 1)
        state.mutate(task, lambda s: s["experiment_results"].pop())
        self.assertFalse(research.summary(task)["test_result_exists"])

    def test_w6_transitions_retry_and_reopen(self):
        task = self.task()
        with self.assertRaises(ValueError): state.step_transition(task, "done", "work")
        state.step_transition(task, "start", "work")
        state.step_transition(task, "fail", "work")
        self.assertEqual(state.summary(task)["next_action"], "retry")
        state.step_transition(task, "start", "work")
        state.step_transition(task, "fail", "work")
        with self.assertRaisesRegex(ValueError, "reopen"): state.step_transition(task, "start", "work")
        state.reopen(task, "retry after diagnosis")
        self.assertEqual(state.events(task)[-1]["type"], "reopened")
        state.step_transition(task, "start", "work")
        state.close(task, "finished")
        with self.assertRaisesRegex(ValueError, "reopen"): state.step_transition(task, "start", "verify")

    def test_w7_repro_unknown_and_documented_behavior(self):
        task = self.task(); folder = research.directory(task); folder.mkdir(parents=True)
        (folder / "experiment.toml").write_text('seeds=[1]\n[hyperparameters]\nlr=0.1\n')
        self.assertEqual(research.repro(task)["status"], "unknown")
        doc = (ROOT / "docs/architecture.md").read_text()
        for term in ("manual step", "unknown", "--origin tool_output", "search", "lease", "project-scope", "gstack commits"):
            self.assertIn(term, doc)
        self.assertNotIn("budget sample-gpu", doc)

    def test_e1_step_done_requires_fresh_evidence(self):
        task = self.task(); state.step_transition(task, "start", "work")
        state.dotted_update(task, "modified_files", "before", append=True)
        # Existing state is not evidence for this start; only an append event counts.
        state.step_transition(task, "done", "work")
        state.step_transition(task, "start", "verify")
        with self.assertRaises(state.EvidenceError): state.step_transition(task, "done", "verify")
        verify_cli = subprocess.run([sys.executable, "-m", "nstack.cli", "step", "done", task, "verify"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(verify_cli.returncode, 2)
        self.assertIn("test_results", verify_cli.stderr)
        state.dotted_update(task, "review_findings", {"finding": "checked"}, append=True)
        state.step_transition(task, "done", "verify")
        state.step_transition(task, "start", "review")
        state.step_transition(task, "done", "review", "manual review", unverified=True)
        self.assertEqual(state.summary(task)["unverified_done"][0]["step"], "review")
        other = self.task(); state.step_transition(other, "start", "work")
        proc = subprocess.run([sys.executable, "-m", "nstack.cli", "step", "done", other, "work"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("modified_files", proc.stderr)
        state.step_transition(other, "done", "work", "no code needed", no_changes=True)

    def test_e2_prefixed_rstack_install(self):
        home = self.root / "home"; home.mkdir()
        install.install("claude", "user", home)
        skill = home / ".claude/skills/rstack-experiment-design/SKILL.md"
        self.assertTrue(skill.is_file())
        self.assertIn("name: rstack-experiment-design", skill.read_text())
        self.assertIn("rstack-experiment-design", registry.by_id("rstack.experiment-design")["invoke"]["claude"])


if __name__ == "__main__": unittest.main()
