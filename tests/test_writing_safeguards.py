"""Consent, step order and evidence of writing tasks when a host leaves the usual path."""
import unittest

from nstack import parallel, router, state
from nstack.classify import WRITING_TYPES
from tests.writing_fixtures import WRITING, WritingCase


class SafeguardCase(WritingCase):
    def cli(self, *args):
        """Exit code and error text of one command."""
        code, _, error = super().cli(*args)
        return code, error

    def task(self, kind, **changes):
        return state.create(self.plan(kind, **changes), "the request")["task_id"]

    def engineering(self, kind="feature"):
        plan = router.build_plan("Implement a small change", None, self.detect(), "claude", {"type": kind, "state_root": self.state})
        return state.create(plan, "Implement a small change")["task_id"]

    def status(self, task, step):
        return state.get(task)["step_status"][step]


class ConsentTests(SafeguardCase):
    def setUp(self):
        super().setUp()
        self.install(*WRITING)
        self.paid = self.task("prose-polish", text="edit", document="paper", language="en")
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
        task = self.engineering()
        state.mutate(task, lambda s: s["step_status"].update({x: "done" for x in s["step_status"] if x != "open_pr"}))
        self.assertEqual(self.cli("step", "start", task, "open_pr")[0], 0)
        for action in ("push", "open_pr"):
            self.assertEqual(self.cli("approve", task, action, "--by", "agent")[0], 0)
        self.assertEqual(self.cli("gate", "check", task, "open_pr")[0], 0)


# Every step that has to be done before a step starts, from what each step reads. The edits come first and the checks read
# the edited text. This table is written by hand, so that a requirement removed from a workflow file fails a test here.
ORDER = {
    "paper-draft": {
        "rubric": (),
        "claims": ("rubric",),
        "draft": ("rubric", "claims"),
        "figure_design": ("rubric", "claims", "draft"),
        "polish": ("rubric", "claims", "draft", "figure_design"),
        "figures": ("rubric", "claims", "draft", "figure_design", "polish"),
        "preflight": ("rubric", "claims", "draft", "figure_design", "polish"),
        "layout": ("rubric", "claims", "draft", "figure_design", "polish"),
    },
    "paper-review": {
        "rubric": (),
        "claims": ("rubric",),
        "preflight": ("rubric",),
        "layout": ("rubric",),
        "figures": ("rubric",),
        "compare": ("rubric",),
        "review": ("rubric", "claims", "preflight", "layout", "figures", "compare"),
        "peer_session": ("rubric", "claims", "preflight", "layout", "figures", "compare", "review"),
    },
    "paper-figures": {"rubric": (), "design": ("rubric",), "audit": ("rubric", "design")},
    "paper-revision": {
        "concerns": (),
        "revise": ("concerns",),
        "figure_design": ("concerns", "revise"),
        "figures": ("concerns", "revise", "figure_design"),
        "preflight": ("concerns", "revise", "figure_design"),
        **dict.fromkeys(("response", "response_check", "response_rewrite"), ("concerns", "revise", "figure_design", "figures", "preflight")),
    },
    "prose-polish": {"polish": ()},
}


class OrderTests(SafeguardCase):
    def open_task(self, kind):
        """A task in which every step is still to do, whatever the reading would have left out."""
        task = self.task(kind)
        self.set(task, **dict.fromkeys(ORDER[kind], "pending"))
        return task

    def set(self, task, **status):
        state.mutate(task, lambda s: s["step_status"].update(status))

    def starts(self, task, step):
        code, error = self.cli("step", "start", task, step)
        self.assertIn(code, (0, 2), error)
        return code == 0

    def test_the_table_covers_every_step_of_every_writing_workflow(self):
        self.assertEqual(set(ORDER), set(WRITING_TYPES))
        for kind, order in ORDER.items():
            with self.subTest(kind=kind):
                self.assertEqual(list(state.get(self.task(kind))["step_status"]), list(order))

    def test_a_step_waits_for_each_prerequisite_whatever_was_skipped_between_them(self):
        for kind, order in ORDER.items():
            task = self.open_task(kind)
            for step, needed in order.items():
                for earlier in needed:
                    between = [x for x in needed if earlier in order[x]]
                    for status in ("pending", "skipped"):
                        self.set(task, **{**dict.fromkeys(needed, "done"), **dict.fromkeys(between, status), earlier: "pending", step: "pending"})
                        with self.subTest(kind=kind, step=step, waits_for=earlier, between=status):
                            self.assertFalse(self.starts(task, step))

    def test_a_step_starts_when_its_prerequisites_are_done_or_skipped(self):
        for kind, order in ORDER.items():
            task = self.open_task(kind)
            for step, needed in order.items():
                for status in ("done", "skipped"):
                    self.set(task, **{**dict.fromkeys(order, "pending"), **dict.fromkeys(needed, status)})
                    with self.subTest(kind=kind, step=step, prerequisites=status):
                        self.assertTrue(self.starts(task, step))

    def test_a_manual_skip_does_not_let_the_next_step_jump_ahead(self):
        for kind, skipped, step, waits_for in (("paper-draft", "claims", "draft", "rubric"), ("paper-revision", "revise", "figure_design", "concerns")):
            with self.subTest(step=step):
                task = self.open_task(kind)
                self.assertEqual(self.cli("step", "skip", task, skipped)[0], 0)
                code, error = self.cli("step", "start", task, step)
                self.assertEqual(code, 2)
                self.assertIn(f"requires completed steps: {waits_for};", error)
                self.assertEqual(self.status(task, step), "pending")
                self.assertEqual(state.summary(task)["next_step"], waits_for)

    def test_resume_offers_the_steps_in_order_with_any_one_step_skipped(self):
        for kind, order in ORDER.items():
            for skipped in (None, *order):
                task, offered = self.open_task(kind), []
                if skipped:
                    state.step_transition(task, "skip", skipped)
                while (step := state.next_step(state.get(task))):
                    offered.append(step)
                    state.step_transition(task, "start", step)
                    state.step_transition(task, "done", step, "test", unverified=True)
                with self.subTest(kind=kind, skipped=skipped):
                    self.assertEqual(offered, [x for x in order if x != skipped])

    def test_parallel_waves_pass_requirements_on_too(self):
        plan = {"task_type": "x", "profile": "engineering", "host": "claude", "steps": [
            {"id": "a", "status": "available", "requires": []}, {"id": "b", "status": "skipped", "requires": ["a"]}, {"id": "c", "status": "available", "requires": ["b"]}]}
        self.assertEqual(parallel.waves(state.create(plan, "x")["task_id"])["waves"], [["a"], ["c"]])


class EvidenceTests(SafeguardCase):
    def running(self, kind, step, **changes):
        task = self.task(kind, **changes)
        state.step_transition(task, "start", step, "test", force=True)
        return task

    def test_empty_values_do_not_close_a_writing_step(self):
        for kind, step, field, changes in (("paper-review", "figures", "review_findings", {}),
                                           ("prose-polish", "polish", "modified_files", {"text": "edit"})):
            for value in ("null", '""', '"  "', "[]", "{}", "[null]", '{"findings": []}'):
                with self.subTest(step=step, value=value):
                    task = self.running(kind, step, **changes)
                    self.assertEqual(self.cli("state", "append", task, field, value)[0], 0)
                    code, error = self.cli("step", "done", task, step)
                    self.assertEqual(code, 2)
                    self.assertIn("an empty value is not evidence", error)
                    self.assertEqual(self.status(task, step), "running")

    def test_a_negative_finding_closes_a_report(self):
        for value in ('"no issues found"', '{"figures_checked": 4, "issues": []}', "0", "false"):
            with self.subTest(value=value):
                task = self.running("paper-review", "figures")
                self.cli("state", "append", task, "review_findings", value)
                self.assertEqual(self.cli("step", "done", task, "figures")[0], 0)

    def test_an_empty_value_next_to_a_finding_does_no_harm(self):
        task = self.running("paper-review", "figures")
        for value in ("null", '"no issues found"', "{}"):
            self.cli("state", "append", task, "review_findings", value)
        self.assertEqual(self.cli("step", "done", task, "figures")[0], 0)

    def test_unverified_with_a_note_still_closes_a_report(self):
        task = self.running("paper-review", "figures")
        self.cli("state", "append", task, "review_findings", "null")
        self.assertEqual(self.cli("step", "done", task, "figures", "--unverified")[0], 2)
        self.assertEqual(self.cli("step", "done", task, "figures", "--unverified", "--note", "no PDF")[0], 0)
        self.assertEqual(state.summary(task)["unverified_done"][0]["note"], "no PDF")

    def test_an_engineering_step_keeps_its_rule(self):
        task = self.engineering()
        state.step_transition(task, "start", "verify", "test", force=True)
        self.assertEqual(self.cli("step", "done", task, "verify")[0], 2)
        self.cli("state", "append", task, "test_results", "null")
        self.assertEqual(self.cli("step", "done", task, "verify")[0], 0)


if __name__ == "__main__":
    unittest.main()
