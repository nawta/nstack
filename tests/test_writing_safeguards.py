"""Consent, step order and evidence of writing tasks when a host leaves the usual path."""
import contextlib
import io
import unittest

from nstack import cli, router, state
from tests.writing_fixtures import WRITING, WritingCase


class SafeguardCase(WritingCase):
    def cli(self, *args):
        """Exit code and error text of one command."""
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as errors:
            code = cli.main(list(args))
        return code, errors.getvalue()

    def task(self, request, kind=None):
        plan = router.build_plan(request, None, self.detect(), "claude", {"type": kind, "state_root": self.state})
        return state.create(plan, request)["task_id"]

    def status(self, task, step):
        return state.get(task)["step_status"][step]


class ConsentTests(SafeguardCase):
    def setUp(self):
        super().setUp()
        self.install(*WRITING)
        self.paid = self.task("Polish the English in my paper")
        self.assertEqual(state.get(self.paid)["selected_skills"][0]["gates"], ["paid_api"])

    def test_only_the_user_can_approve_a_paid_step(self):
        for by in ("agent", "claude", "config", "User", ""):
            with self.subTest(by=by):
                code, error = self.cli("approve", self.paid, "paid_api", "--by", by)
                self.assertEqual(code, 3)
                self.assertIn("Ask the user", error)
                self.assertEqual(state.get(self.paid)["approvals"], {})
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 3)

    def test_a_paid_step_does_not_start_before_the_approval_and_starts_after_it(self):
        for options in ((), ("--force", "--note", "in a hurry")):
            with self.subTest(options=options):
                code, error = self.cli("step", "start", self.paid, "polish", *options)
                self.assertEqual(code, 3)
                self.assertIn(f"Ask the user. Only after an explicit yes, run: nstack approve {self.paid} paid_api --by user", error)
                self.assertEqual(self.status(self.paid, "polish"), "pending")
        self.assertEqual(self.cli("approve", self.paid, "paid_api", "--by", "user")[0], 0)
        self.assertEqual(self.cli("step", "start", self.paid, "polish")[0], 0)
        self.assertEqual(self.cli("step", "done", self.paid, "polish", "--no-changes", "--note", "text returned in chat")[0], 0)

    def test_a_paid_step_that_already_runs_does_not_close_before_the_approval(self):
        # Earlier versions could start such a step, and took an approval from anyone.
        state.mutate(self.paid, lambda s: s["step_status"].update(polish="running"))
        state.mutate(self.paid, lambda s: s["approvals"].update(paid_api={"by": "agent"}))
        for options in ((), ("--no-changes", "--note", "chat"), ("--unverified", "--note", "chat")):
            with self.subTest(options=options):
                self.assertEqual(self.cli("step", "done", self.paid, "polish", *options)[0], 3)
                self.assertEqual(self.status(self.paid, "polish"), "running")
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 3)

    def test_the_other_gates_keep_their_rules(self):
        task = self.task("Implement a small change", "feature")
        state.mutate(task, lambda s: s["step_status"].update({x: "done" for x in s["step_status"] if x != "open_pr"}))
        self.assertEqual(self.cli("step", "start", task, "open_pr")[0], 0)
        for action in ("push", "open_pr"):
            self.assertEqual(self.cli("approve", task, action, "--by", "agent")[0], 0)
        self.assertEqual(self.cli("gate", "check", task, "open_pr")[0], 0)


if __name__ == "__main__":
    unittest.main()
