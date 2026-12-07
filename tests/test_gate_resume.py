import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nstack import cli, state


def run(*argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            return cli.main(list(argv))
        except SystemExit as exc:
            return exc.code


class GateResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"NSTACK_STATE_ROOT": str(Path(tmp.name) / "state")})
        env.start(); self.addCleanup(env.stop)
        plan = {"task_type": "bug-fix", "profile": "engineering", "host": "claude", "steps": [
            {"id": "open_pr", "status": "available", "capability": "open_pr", "requires": [], "gates": ["open_pr", "push"]}]}
        self.task = state.create(plan, "task")["task_id"]

    def test_task_continues_after_missing_approval_is_given(self):
        self.assertEqual(run("gate", "check", self.task, "open_pr"), 3)
        self.assertEqual(state.get(self.task)["status"], "blocked")
        run("approve", self.task, "open_pr", "--by", "user")
        run("approve", self.task, "push", "--by", "user")
        self.assertEqual(run("gate", "check", self.task, "open_pr"), 0)
        self.assertEqual(state.get(self.task)["status"], "active")
        self.assertEqual(run("step", "start", self.task, "open_pr"), 0)

    def test_second_failure_block_is_not_lifted_by_gate(self):
        state.mutate(self.task, lambda s: s.update(status="blocked", block_reason={"kind": "failures", "step": "open_pr"}))
        run("approve", self.task, "open_pr", "--by", "user")
        run("approve", self.task, "push", "--by", "user")
        run("gate", "check", self.task, "open_pr")
        self.assertEqual(state.get(self.task)["status"], "blocked")
        self.assertEqual(state.get(self.task)["block_reason"], {"kind": "failures", "step": "open_pr"})

    def test_closed_and_budget_block_are_not_changed_by_gate(self):
        for status, reason in (("closed", None), ("blocked", {"kind": "budget", "step": "open_pr"})):
            with self.subTest(status=status):
                state.mutate(self.task, lambda s: s.update(status=status, block_reason=reason))
                self.assertEqual(run("gate", "check", self.task, "open_pr"), 3)
                self.assertEqual(state.get(self.task)["status"], status)
                self.assertEqual(state.get(self.task)["block_reason"], reason)

    def test_reopen_resets_failure_counter_but_keeps_history(self):
        state.mutate(self.task, lambda s: s.update(status="blocked", block_reason={"kind": "failures", "step": "open_pr"}, failures_since_reopen={"open_pr": 2}, known_failures=[{"step": "open_pr"}, {"step": "open_pr"}]))
        state.reopen(self.task, "retry")
        item = state.get(self.task)
        self.assertIsNone(item["block_reason"])
        self.assertEqual(item["failures_since_reopen"], {})
        self.assertEqual(len(item["known_failures"]), 2)

    def test_other_gate_does_not_resume_blocked_step(self):
        self.assertEqual(run("gate", "check", self.task, "open_pr"), 3)
        state.mutate(self.task, lambda s: s["selected_skills"].append({"id": "other", "status": "available", "capability": "open_pr", "requires": [], "gates": []}))
        self.assertEqual(run("gate", "check", self.task, "other"), 0)
        item = state.get(self.task)
        self.assertEqual(item["status"], "blocked")
        self.assertEqual(item["block_reason"], {"kind": "gate", "step": "open_pr"})


if __name__ == "__main__":
    unittest.main()
