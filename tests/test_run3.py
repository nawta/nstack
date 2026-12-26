import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import parallel, research, retro, state

ROOT = Path(__file__).resolve().parents[1]


class Run3Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name); self.repo = self.root / "repo"; self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Tester"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "test@example.test"], check=True)
        (self.repo / "eval.py").write_text("SCORE = 1\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "eval.py"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "init"], check=True)
        self.old = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, self.old)
        env = patch.dict(os.environ, {"NSTACK_STATE_ROOT": str(self.repo / ".nstack"), "NSTACK_HOME_OVERRIDE": str(self.root / "home")})
        env.start(); self.addCleanup(env.stop)
        plan = {"task_type": "research", "profile": "research", "host": "codex", "steps": [
            {"id": "a", "status": "available", "requires": []},
            {"id": "b", "status": "available", "requires": ["a"]},
            {"id": "c", "status": "available", "requires": ["a"]},
            {"id": "d", "status": "available", "requires": ["b", "c"]}]}
        self.task = state.create(plan, "toy research")["task_id"]

    def fill_spec(self):
        path = Path(research.init(self.task)["path"])
        path.write_text('question = "Does speed improve?"\nhypotheses = ["faster increases score"]\n'
                        'baselines = ["current"]\ncontrols = []\nablations = []\nseeds = [1, 2]\n'
                        'stop_rule = "Stop after 2 trials"\n[metric]\nname = "score"\n'
                        'direction = "maximize"\ndefinition = "accuracy on held-out records"\n'
                        '[splits]\ntrain = "train"\ndev = "dev"\ntest = "test"\ntest_locked = true\n'
                        '[statistics]\ntest = "paired"\nalpha = 0.05\ncorrection = "none"\n'
                        'min_effect = "0.1"\npower_note = "pilot"\n[budget]\ngpu_hours = 1\n'
                        'max_trials = 1\nwall_minutes = 10\n[evaluator]\nfiles = ["eval.py"]\n')
        return path

    def test_research_guards_and_journal(self):
        spec = self.fill_spec(); self.assertTrue(research.validate(self.task)["valid"])
        research.freeze(self.task)
        with self.assertRaises(research.ResearchError): research.trial(self.task, "faster increases score", "exploratory", "test", 1)
        with self.assertRaises(research.ResearchError): research.confirm(self.task, 1)
        record, code = research.trial(self.task, "faster increases score", "exploratory", "dev", 1, 1, "discard")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads((spec.parent / "trials.jsonl").read_text().splitlines()[0])["status"], "discard")
        _, code = research.trial(self.task, "faster increases score", "exploratory", "dev", 2, 2)
        self.assertEqual(code, 4)
        state.approve(self.task, "final_test_set", "user")
        research.confirm(self.task, 3)
        with self.assertRaises(research.ResearchError): research.confirm(self.task, 4)
        self.assertTrue(research.summary(self.task)["test_result_exists"])
        (self.repo / "eval.py").write_text("SCORE = 2\n")
        with self.assertRaises(research.ResearchError) as error: research.trial(self.task, "faster increases score", "exploratory", "dev", 1)
        self.assertEqual(error.exception.code, 5)
        self.assertIn("eval.py", str(error.exception))
        cli = subprocess.run([sys.executable, str(ROOT / "bin/nstack"), "research", "trial", self.task,
                              "--hypothesis", "faster increases score", "--phase", "exploratory",
                              "--split", "dev", "--metric", "1"], capture_output=True, text=True)
        self.assertEqual(cli.returncode, 5)
        self.assertIn("eval.py", cli.stderr)
        research.freeze(self.task, refreeze=True, reason="correct evaluator")
        self.assertTrue(state.get(self.task)["experiment_results"][0]["pre_refreeze"])
        self.assertTrue(json.loads((spec.parent / "trials.jsonl").read_text().splitlines()[0])["pre_refreeze"])

    def test_repro_in_temp_git_repo(self):
        self.fill_spec(); (self.repo / "config.txt").write_text("lr = 0.2\n")
        spec = research.directory(self.task) / "experiment.toml"
        with spec.open("a") as out: out.write("\n[hyperparameters]\nlr = 0.1\n")
        result = research.repro(self.task, config_glob="config*.txt")
        self.assertEqual(result["status"], "issues")
        self.assertEqual(result["untracked_count"] > 0, True)
        self.assertTrue((spec.parent / "repro.json").exists())

    def test_waves_and_worktree(self):
        self.assertEqual(parallel.waves(self.task)["waves"], [["a"], ["b", "c"], ["d"]])
        mapping = self.root / "files.json"; mapping.write_text(json.dumps({"b": ["src/*.py"], "c": ["src/x.py"]}))
        self.assertEqual(parallel.waves(self.task, mapping)["waves"], [["a"], ["b"], ["c"], ["d"]])
        (self.repo / ".nstack/config.toml").write_text("[execution]\nmax_parallel_agents = 1\n")
        self.assertEqual(parallel.waves(self.task)["waves"], [["a"], ["b"], ["c"], ["d"]])
        added = parallel.worktree_add(self.task, "b")
        self.assertTrue(Path(added["path"]).exists())
        self.assertIn("b", parallel.worktree_list(self.task))
        (Path(added["path"]) / "dirty.txt").write_text("x")
        with self.assertRaises(ValueError): parallel.worktree_remove(self.task, "b")
        (Path(added["path"]) / "dirty.txt").unlink()
        parallel.worktree_remove(self.task, "b")

    def test_lock_contention(self):
        with parallel.held_lock("gpu:0"):
            code = 'from nstack.parallel import held_lock\nwith held_lock("gpu:0"):\n print("acquired")'
            env = os.environ.copy(); env["PYTHONPATH"] = str(ROOT)
            p = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True)
            self.assertNotEqual(p.returncode, 0)
        lease = parallel.lock_acquire("gpu:0", task=self.task)
        self.assertTrue(lease["advisory"])
        self.assertTrue(parallel.lock_status()["gpu:0"]["active"])
        parallel.lock_release("gpu:0")

    def test_retro_synthetic(self):
        state.step_transition(self.task, "skip", "b", "not needed")
        state.step_transition(self.task, "start", "c", note="synthetic fixture", force=True)
        state.step_transition(self.task, "fail", "c", "Timeout 123")
        state.step_transition(self.task, "start", "c", note="synthetic fixture", force=True)
        state.dotted_update(self.task, "test_results", {"result": "passed"}, append=True)
        state.step_transition(self.task, "done", "c")
        state.mutate(self.task, lambda s: s.update(status="closed"))
        result = retro.report(root=self.repo / ".nstack", write=True)
        self.assertEqual(result["workflows"]["research"]["failed_then_retried"]["c"], 1)
        self.assertIn("b", result["workflows"]["research"]["always_skipped"])
        self.assertTrue(Path(result["path"]).exists())
        events = state.task_dir(self.task) / "events.jsonl"
        with events.open("a") as out:
            out.write(json.dumps({"ts": state.now(), "type": "gate_failed", "step": "d", "data": {"missing": ["push"]}}) + "\n")
        rejected = retro.report(root=self.repo / ".nstack", write=True)["rejected_proposals"]
        self.assertTrue(any(x["violations"][0]["key"] == "execution.auto_push" for x in rejected))


if __name__ == "__main__": unittest.main()
