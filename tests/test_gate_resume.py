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
        self.assertEqual(run("gate", "check", self.task, "open_pr"), 3)
        run("approve", self.task, "open_pr", "--by", "user")
        run("approve", self.task, "push", "--by", "user")
        state.mutate(self.task, lambda s: s["known_failures"].extend([{"step": "open_pr"}, {"step": "open_pr"}]), "step_fail", "open_pr")
        run("gate", "check", self.task, "open_pr")
        self.assertEqual(state.get(self.task)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
