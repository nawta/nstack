"""Consent, step order and evidence of writing tasks when a host leaves the usual path."""
import contextlib
import json
import os
import resource
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from nstack import parallel, router, state
from nstack.classify import WRITING_TYPES
from tests.writing_fixtures import ROOT, WRITING, WritingCase, least


class SafeguardCase(WritingCase):
    def cli(self, *args):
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
        self.paid = self.task("prose-polish", text="edit", document="paper", language="en", use=["humanizer_academic"])
        self.assertEqual(self.saved(self.paid, "polish")["gates"], ["paid_api"])
        state.step_transition(self.paid, "skip", "rubric")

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

    def test_the_gate_of_a_paid_step_comes_from_its_owner_and_not_from_the_saved_step(self):
        state.mutate(self.paid, lambda s: [step.update(gates=[]) for step in s["selected_skills"]] and None)
        code, _ = self.cli("step", "start", self.paid, "polish")
        self.assertEqual((code, self.status(self.paid, "polish")), (3, "pending"))
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 3)
        self.assertEqual(self.cli("approve", self.paid, "paid_api", "--by", "user")[0], 0)
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 0)
        self.assertEqual(self.cli("step", "start", self.paid, "polish")[0], 0)

    def test_a_task_that_waits_at_a_gate_names_the_approval_and_then_the_check(self):
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 3)
        code, error = self.cli("step", "start", self.paid, "polish")
        self.assertEqual(code, 3)
        self.assertIn(f"Only after an explicit yes, run nstack approve {self.paid} paid_api --by user, and then nstack gate check {self.paid} polish.", error)
        self.assertEqual(state.summary(self.paid)["cannot_run"], error.removeprefix("nstack: ").strip())
        self.assertEqual(self.cli("approve", self.paid, "paid_api", "--by", "user")[0], 0)
        code, error = self.cli("step", "start", self.paid, "polish")
        self.assertEqual(code, 3)
        self.assertIn(f"is recorded. To go on, run nstack gate check {self.paid} polish", error)
        self.assertNotIn("reopen", error)
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 0)
        self.assertEqual(self.cli("step", "start", self.paid, "polish")[0], 0)

    def test_after_a_no_the_task_goes_on_without_the_step(self):
        task = self.engineering()
        self.assertEqual(self.cli("gate", "check", task, "open_pr")[0], 3)
        self.assertEqual(self.cli("step", "skip", task, "open_pr")[0], 3)
        self.assertEqual(self.cli("reopen", task, "--reason", "the user opens the PR")[0], 0)
        self.assertEqual(self.cli("step", "skip", task, "open_pr", "--note", "the user opens the PR")[0], 0)
        self.assertIsNone(state.summary(task)["cannot_run"])

    def test_a_task_that_failed_twice_still_needs_to_be_reopened(self):
        task = self.task("prose-polish", text="edit")
        for _ in range(2):
            state.step_transition(task, "start", "polish")
            state.step_transition(task, "fail", "polish")
        code, error = self.cli("step", "start", task, "polish")
        self.assertEqual(code, 1)
        self.assertIn(f"run nstack reopen {task} --reason R", error)

    def test_the_other_gates_keep_their_rules(self):
        task = self.engineering()
        state.mutate(task, lambda s: s["step_status"].update({x: "done" for x in s["step_status"] if x != "open_pr"}))
        self.assertEqual(self.cli("step", "start", task, "open_pr")[0], 0)
        for action in ("push", "open_pr"):
            self.assertEqual(self.cli("approve", task, action, "--by", "agent")[0], 0)
        self.assertEqual(self.cli("gate", "check", task, "open_pr")[0], 0)


class PanelConsentTests(SafeguardCase):
    def setUp(self):
        super().setUp()
        self.install(*WRITING)

    def ready(self, kind, **changes):
        """A task with a panel in which every step before the panel is over."""
        task = self.task(kind, panel=["claude", "codex"], **changes)
        for step in ORDER[kind]["panel"]:
            if self.status(task, step) == "pending":
                state.step_transition(task, "skip", step)
        return task

    def test_a_panel_waits_for_the_approval_of_the_user_which_nothing_else_replaces(self):
        for kind in ("paper-review", "paper-improve"):
            task = self.ready(kind, use=["paper-writing"])
            with self.subTest(kind=kind):
                for options in ((), ("--force", "--note", "in a hurry")):
                    code, error = self.cli("step", "start", task, "panel", *options)
                    self.assertEqual((code, self.status(task, "panel")), (3, "pending"))
                    self.assertIn(f"Only after an explicit yes, run: nstack approve {task} paid_api --by user", error)
                self.assertEqual(self.cli("approve", task, "paid_api", "--by", "agent")[0], 3)
                self.assertEqual(self.cli("gate", "check", task, "panel")[0], 3)
                self.assertEqual(self.cli("approve", task, "paid_api", "--by", "user")[0], 0)
                self.assertEqual(self.cli("gate", "check", task, "panel")[0], 0)
                self.assertEqual(self.cli("step", "start", task, "panel")[0], 0)

    def test_a_saved_panel_cannot_leave_out_its_gate_whoever_owns_it(self):
        for changes in ({"gates": [], "side_effects": []}, {"gates": [], "side_effects": [], "owner": "builtin.paper-check"}):
            task = self.ready("paper-review")
            state.mutate(task, lambda s: [step.update(changes) for step in s["selected_skills"]] and None)
            with self.subTest(changes=changes):
                self.assertEqual((self.cli("step", "start", task, "panel")[0], self.status(task, "panel")), (3, "pending"))

    def test_a_panel_that_the_stored_reading_does_not_ask_for_does_not_start(self):
        task = self.ready("paper-review")
        self.assertEqual(self.cli("approve", task, "paid_api", "--by", "user")[0], 0)
        for change in (lambda s: s["reading"].update(panel=[]), lambda s: s["reading"].pop("panel") and None):
            state.mutate(task, change)
            code, error = self.cli("step", "start", task, "panel", "--force", "--note", "x")
            self.assertEqual((code, self.status(task, "panel")), (2, "pending"))
            self.assertIn("the reading of the task does not ask for it", error)
        state.mutate(task, lambda s: s["reading"].update(panel=["claude", "codex"]))
        self.assertEqual(self.cli("step", "start", task, "panel")[0], 0)

    def test_the_brief_says_what_to_ask_the_user_and_what_to_do_after_a_no(self):
        for kind in ("paper-review", "paper-improve"):
            brief = self.step(self.plan(kind, panel=["claude", "codex"]), "panel")["brief"]
            for words in ("sends the paper to the services behind the command lines of Claude and Codex, as pictures of its pages, or as the whole text file with its comments if the draft has no PDF.", "name these services", "whether every co-author agrees that this version of the paper goes to them", "an employer, a sponsor, a data agreement or the venue forbids it", "with `--supersedes` and this task, and with `panel` = `[]` or the reviewers that the user agrees to"):
                with self.subTest(kind=kind, words=words):
                    self.assertIn(words, brief)
            self.assertNotIn("skills.refuse", brief)
            # A yes from before the plan saves the second question and not the gate, which the test above holds.
            self.assertIn("Do not ask a second time if the user said yes to all of this before the plan and the paper did not change since. Item 5 of the nstack skill says when such a yes counts and how to record it. Ask in every other case.", brief)

    def test_no_approval_covers_two_steps(self):
        # An approval is recorded for the task, so a type with two such steps would take one yes for both.
        for kind in WRITING_TYPES:
            for changes in ({}, {"use": ["humanizer_academic"], "language": "en", "document": "paper", "text": "edit", "polish": "edit"}):
                given = {field: value for field, value in {**changes, "panel": ["claude", "codex"]}.items() if field == "use" or field in least(kind)}
                with self.subTest(kind=kind, reading=given):
                    self.assertLessEqual(sum(bool(step["gates"]) for step in self.active(self.plan(kind, **given)).values()), 1)


class OneYesTests(SafeguardCase):
    """A yes to a text that leaves the agent is for one attempt."""

    def setUp(self):
        super().setUp()
        self.install(*WRITING)

    def ready(self):
        """A task of each kind that sends a text, with the step that sends it, which can start as soon as the user says yes."""
        for kind, step, changes in (("paper-review", "panel", {"panel": ["gemini"]}), ("paper-improve", "panel", {"panel": ["gemini"]}), ("prose-polish", "polish", {"text": "edit", "document": "paper", "language": "en", "use": ["humanizer_academic"]})):
            request = f"Look at paper {len(state.every())}"
            task = state.create(self.plan(kind, request, **changes), request)["task_id"]
            for name in ORDER[kind][step]:
                if self.status(task, name) == "pending":
                    state.step_transition(task, "skip", name)
            yield task, step

    def say_yes(self, task, step):
        self.assertEqual(self.cli("approve", task, "paid_api", "--by", "user", "--note", "Gemini, and every co-author agrees"), (0, ""))
        self.assertEqual(self.cli("gate", "check", task, step)[0], 0)

    def refused_until_a_new_yes(self, task, step, action="start"):
        """No option gets a step past the missing yes, and the error says that the earlier one does not count."""
        self.assertNotIn("paid_api", state.get(task)["approvals"])
        for options in ((), ("--force", "--note", "again") if action == "start" else ("--unverified", "--note", "again")):
            code, error = self.cli("step", action, task, step, *options)
            self.assertEqual(code, 3, error)
            self.assertIn("A yes is for one attempt, so one for an earlier attempt does not count", error)
        self.assertEqual(self.cli("gate", "check", task, step)[0], 3)
        self.assertIn("A yes is for one attempt, so one for an earlier attempt does not count", state.summary(task)["cannot_run"])
        self.say_yes(task, step)
        self.assertEqual(self.cli("step", action, task, step, *(("--unverified", "--note", "again") if action == "done" else ())), (0, ""))

    def test_an_attempt_that_failed_used_up_its_yes_and_the_history_keeps_it(self):
        for task, step in self.ready():
            with self.subTest(step=step, task=state.get(task)["task_type"]):
                self.say_yes(task, step)
                self.assertEqual(self.cli("step", "start", task, step), (0, ""))
                self.assertEqual(self.cli("step", "fail", task, step, "--note", "interrupted"), (0, ""))
                self.assertEqual((state.summary(task)["next_step"], state.summary(task)["next_action"]), (step, "retry"))
                self.refused_until_a_new_yes(task, step)
                # The second failure blocks the task. Reopening ends a yes, so none is taken before it.
                self.assertEqual(self.cli("step", "fail", task, step, "--note", "interrupted again"), (0, ""))
                code, error = self.cli("approve", task, "paid_api", "--by", "user")
                self.assertEqual(code, 1)
                self.assertIn(f"run nstack reopen {task} --reason R", error)
                self.assertEqual(self.cli("reopen", task, "--reason", "retry"), (0, ""))
                self.refused_until_a_new_yes(task, step)
                self.assertEqual(self.cli("step", "done", task, step, "--unverified", "--note", "test"), (0, ""))
                history = state.events(task)
                self.assertEqual(sum(event["type"] == "approval" for event in history), 3)
                ended = [(event["type"], event["data"]["ended_approvals"]["paid_api"]) for event in history if "ended_approvals" in event["data"]]
                self.assertEqual([(kind, yes["by"], yes["note"]) for kind, yes in ended], [("step_fail", "user", "Gemini, and every co-author agrees")] * 2)
                self.assertEqual(state.get(task)["approvals"]["paid_api"]["by"], "user")

    def test_a_task_that_was_reopened_asks_again_for_a_step_that_waits_and_for_one_that_runs(self):
        def close(task): state.close(task, "later")
        def budget(task): state.mutate(task, lambda s: s.update(status="blocked", block_reason={"kind": "budget", "step": "panel"}))
        for stop in (close, budget):
            for runs in (False, True):
                for task, step in self.ready():
                    with self.subTest(stop=stop.__name__, runs=runs, step=step):
                        self.say_yes(task, step)
                        if runs:
                            self.assertEqual(self.cli("step", "start", task, step), (0, ""))
                        stop(task)
                        self.assertEqual(self.cli("reopen", task, "--reason", "go on"), (0, ""))
                        self.assertEqual(state.events(task)[-1]["data"]["ended_approvals"]["paid_api"]["by"], "user")
                        self.refused_until_a_new_yes(task, step, "done" if runs else "start")

    def test_a_yes_that_was_given_before_the_text_changed_does_not_count_after_it(self):
        task = self.task("paper-draft", text="edit", polish="edit", language="en", use=["humanizer_academic"])
        self.say_yes(task, "polish")
        for step in ("rubric", "claims"):
            state.step_transition(task, "start", step)
            state.step_transition(task, "done", step, "test", unverified=True)
        # A step that only reads leaves the text as the user knew it.
        self.assertEqual(self.cli("gate", "check", task, "polish")[0], 0)
        self.assertEqual(self.cli("step", "start", task, "draft"), (0, ""))
        self.assertEqual(state.events(task)[-1]["data"]["ended_approvals"]["paid_api"]["by"], "user")
        self.assertEqual(self.cli("step", "done", task, "draft", "--no-changes", "--note", "test"), (0, ""))
        self.assertEqual(self.cli("step", "skip", task, "questions"), (0, ""))
        self.refused_until_a_new_yes(task, "polish")

    def test_nothing_else_ends_a_yes_and_no_other_approval_ends_like_this(self):
        for task, step in self.ready():
            self.say_yes(task, step)
            others = [name for name in state.get(task)["step_status"] if self.status(task, name) == "pending" and name != step and "edits_files" not in self.saved(task, name)["side_effects"]]
            for name in others:
                for action in ("start", "fail"):
                    state.step_transition(task, action, name, "test", force=action == "start")
            with self.subTest(step=step, others=others):
                self.assertEqual(state.get(task)["approvals"]["paid_api"]["by"], "user")
                self.assertEqual(self.cli("step", "start", task, step, "--force", "--note", "test"), (0, ""))
                self.assertEqual(self.cli("step", "done", task, step, "--unverified", "--note", "test"), (0, ""))
        task = self.engineering()
        for action in ("push", "open_pr"):
            state.approve(task, action, "user")
        for action in ("start", "fail", "start", "fail"):
            state.step_transition(task, action, "implement", "test", force=action == "start")
        self.assertEqual(self.cli("reopen", task, "--reason", "again"), (0, ""))
        self.assertEqual(set(state.get(task)["approvals"]), {"push", "open_pr"})
        self.assertFalse([event for event in state.events(task) if "ended_approvals" in event["data"]])


# Every step that has to be done before a step starts, from what each step reads. The edits come first and the checks read
# the edited text, except that the polishing works from the open questions. This table is written by hand, so that a requirement removed from a workflow file fails a test here.
ORDER = {
    "paper-draft": {
        "rubric": (),
        "claims": ("rubric",),
        "draft": ("rubric", "claims"),
        "figure_design": ("rubric", "claims", "draft"),
        "figure_drawing": ("rubric", "claims", "draft", "figure_design"),
        "questions": ("rubric", "claims", "draft", "figure_design", "figure_drawing"),
        "polish": ("rubric", "claims", "draft", "figure_design", "figure_drawing", "questions"),
        "polish_feedback": ("rubric", "claims", "draft", "figure_design", "figure_drawing", "questions"),
        "figures": ("rubric", "claims", "draft", "figure_design", "figure_drawing", "questions", "polish"),
        "preflight": ("rubric", "claims", "draft", "figure_design", "figure_drawing", "questions", "polish"),
        "layout": ("rubric", "claims", "draft", "figure_design", "figure_drawing", "questions", "polish"),
    },
    "paper-improve": {"rubric": (), "questions": ("rubric",), "panel": ("rubric",), "record": ("rubric", "questions", "panel"), "improve": ("rubric", "questions", "record", "panel")},
    "paper-review": {
        "rubric": (),
        "claims": ("rubric",),
        "questions": ("rubric",),
        "preflight": ("rubric",),
        "layout": ("rubric",),
        "figures": ("rubric",),
        "compare": ("rubric",),
        "packet": ("rubric",),
        "panel": ("rubric", "packet"),
        "review": ("rubric", "claims", "questions", "preflight", "layout", "figures", "compare", "packet", "panel"),
        "peer_session": ("rubric", "claims", "questions", "preflight", "layout", "figures", "compare", "packet", "panel", "review"),
    },
    "paper-figures": {"rubric": (), "design": ("rubric",), "draw": ("rubric", "design"), "audit": ("rubric", "design", "draw")},
    "paper-revision": {
        "rubric": (),
        "concerns": ("rubric",),
        "revise": ("rubric", "concerns"),
        "figure_design": ("rubric", "concerns", "revise"),
        "figure_drawing": ("rubric", "concerns", "revise", "figure_design"),
        "figures": ("rubric", "concerns", "revise", "figure_design", "figure_drawing"),
        "preflight": ("rubric", "concerns", "revise", "figure_design", "figure_drawing"),
        **dict.fromkeys(("response", "response_check", "response_rewrite"), ("rubric", "concerns", "revise", "figure_design", "figure_drawing", "figures", "preflight")),
    },
    "paper-plan": {"rubric": (), "plan": ("rubric",)},
    "prose-polish": {"rubric": (), "polish": ("rubric",), "polish_feedback": ("rubric",)},
}


class OrderTests(SafeguardCase):
    def open_task(self, kind):
        """A task in which every step is still to do, whatever the reading would have left out, with the approval that one of them needs."""
        task = self.task(kind, **({"panel": ["claude"]} if "panel" in ORDER[kind] else {}))
        state.approve(task, "paid_api", "user")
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
        for kind, skipped, step, waits_for in (("paper-draft", "claims", "draft", "rubric"), ("paper-revision", "concerns", "revise", "rubric")):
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

    def test_parallel_waves_follow_the_live_statuses(self):
        task = self.task("paper-draft", text="edit")
        waves = lambda: parallel.waves(task)["waves"]
        self.assertEqual(waves(), [["rubric"], ["claims"], ["draft"], ["questions"], ["preflight"]])
        self.assertEqual(self.cli("step", "skip", task, "claims")[0], 0)
        self.assertEqual(waves(), [["rubric"], ["draft"], ["questions"], ["preflight"]])
        state.step_transition(task, "start", "rubric")
        self.assertEqual(waves(), [["rubric"], ["draft"], ["questions"], ["preflight"]])
        state.step_transition(task, "done", "rubric", "test", unverified=True)
        self.assertEqual(waves(), [["draft"], ["questions"], ["preflight"]])

    def test_a_note_has_to_say_something(self):
        for note in ((), ("--note", ""), ("--note", " \t"), ("--note", "\u200b"), ("--note", "\u3164\u00ad")):
            with self.subTest(note=note):
                task = self.task("prose-polish", text="edit")
                self.assertEqual(self.cli("step", "start", task, "polish", "--force", *note)[0], 2)
                self.assertEqual(self.status(task, "polish"), "pending")
                self.assertEqual(self.cli("step", "start", task, "polish")[0], 0)
                for option in ("--no-changes", "--unverified"):
                    self.assertEqual(self.cli("step", "done", task, "polish", option, *note)[0], 2)
                self.assertEqual(self.status(task, "polish"), "running")
                self.assertEqual(self.cli("step", "done", task, "polish", "--no-changes", "--note", "text returned in chat")[0], 0)

    def test_forcing_a_step_does_not_waive_its_prerequisites_for_the_steps_after_it(self):
        task = self.task("paper-draft", text="edit")
        self.assertEqual(self.cli("step", "start", task, "draft", "--force", "--note", "the user has the claims")[0], 0)
        self.assertEqual(self.cli("step", "done", task, "draft", "--no-changes", "--note", "text returned in chat")[0], 0)
        code, error = self.cli("step", "start", task, "preflight")
        self.assertEqual(code, 2)
        self.assertIn("requires completed steps: claims, questions, rubric;", error)
        self.assertEqual(state.summary(task)["next_step"], "rubric")
        for step in ("rubric", "claims", "questions"):
            self.assertEqual(self.cli("step", "skip", task, step)[0], 0)
        self.assertEqual(self.cli("step", "start", task, "preflight")[0], 0)


class HostFieldTests(SafeguardCase):
    """`state set` and `state append` reach only what the host is meant to write."""

    def setUp(self):
        super().setUp()
        self.install(*WRITING)
        self.paid = self.task("prose-polish", text="edit", document="paper", language="en", use=["humanizer_academic"])

    def test_the_plan_the_approvals_and_the_statuses_cannot_be_written(self):
        before = state.get(self.paid)
        for path, value in (("selected_skills", "[]"), ("selected_skills.0.gates", "[]"), ("selected_skills.0.requires", "[]"), ("selected_skills.0.side_effects", '["edits_files"]'), ("approvals", '{"paid_api": {"by": "user"}}'),
                            ("approvals.paid_api", '{"by": "user"}'), ("step_status.polish", '"done"'), ("status", '"active"'), ("reading.text", '"edit"'), ("superseded", "false"), ("memory_candidates", "[]"), ("experiment_results", "[]"),
                            ("resource_budget.limits", "{}"), ("known_failures", "[]"), ("nothing_like_it", "1"), ("", "1")):
            for action in ("set", "append"):
                with self.subTest(action=action, path=path):
                    code, error = self.cli("state", action, self.paid, path, value)
                    self.assertEqual(code, 2)
                    self.assertIn("change only through plan, approve and step", error)
        self.assertEqual(state.get(self.paid), before)
        self.assertEqual(self.cli("gate", "check", self.paid, "polish")[0], 3)
        state.mutate(self.paid, lambda s: s.update(status="active", block_reason=None))
        self.assertEqual(self.cli("step", "start", self.paid, "polish")[0], 3)

    def test_the_notes_of_the_host_can_be_written(self):
        for field in ("requirements", "constraints", "acceptance_criteria", "design_decisions", "remaining_tasks"):
            with self.subTest(field=field):
                self.assertEqual(self.cli("state", "set", self.paid, field, '["one"]')[0], 0)
                self.assertEqual(self.cli("state", "append", self.paid, field, '"two"')[0], 0)
                self.assertEqual(self.cli("state", "set", self.paid, f"{field}.0", '"first"')[0], 0)
                self.assertEqual(state.get(self.paid)[field], ["first", "two"])

    def test_evidence_is_only_appended(self):
        for field, value in (("review_findings", '"checked"'), ("modified_files", '"main.tex"'), ("test_results", '"3 passed"')):
            with self.subTest(field=field):
                self.assertEqual(self.cli("state", "append", self.paid, field, value)[0], 0)
                for action, path, other in (("set", field, "[]"), ("set", f"{field}.0", '"x"'), ("append", f"{field}.0", '"x"')):
                    self.assertEqual(self.cli("state", action, self.paid, path, other)[0], 2)
                self.assertEqual(state.get(self.paid)[field], [json.loads(value)])


class EvidenceTests(SafeguardCase):
    def running(self, kind, step, **changes):
        task = self.task(kind, **changes)
        state.step_transition(task, "start", step, "test", force=True)
        return task

    def test_a_value_without_content_is_no_evidence(self):
        for kind, step, field, changes, empty in (
            ("paper-review", "figures", "review_findings", {}, ("[0]", "[false]", '{"findings": []}', '{"findings": null}', '{"": "x"}', '{"\\u200b": "x"}')),
            ("prose-polish", "polish", "modified_files", {"text": "edit"}, ("1", '["main.tex"]', '{"path": "main.tex"}', '"\\u0000"', '"main\\u0000.tex"')),
        ):
            for value in ("null", "false", "true", "0", '""', '"  "', "[]", "{}", "[null]", '"\\u200b"', '"\\u2060\\ufe0f"', '"\\u3164"', *empty):
                with self.subTest(step=step, value=value):
                    task = self.running(kind, step, **changes)
                    self.assertEqual(self.cli("state", "append", task, field, value)[0], 2)
                    self.assertEqual(state.get(task)[field], [])
                    self.assertEqual(self.cli("step", "done", task, step)[0], 2)
                    self.assertEqual(self.status(task, step), "running")

    def test_a_negative_finding_closes_a_report(self):
        for value in ('"no issues found"', '{"figures_checked": 4, "issues": []}', '{"issues": 0}', '["Figure 1: legible"]', '{"legible": false}'):
            with self.subTest(value=value):
                task = self.running("paper-review", "figures")
                self.assertEqual(self.cli("state", "append", task, "review_findings", value)[0], 0)
                self.assertEqual(self.cli("step", "done", task, "figures")[0], 0)

    def test_evidence_counts_only_for_the_attempt_and_the_step_that_it_was_recorded_in(self):
        task = self.running("paper-review", "rubric")
        self.assertEqual(self.cli("state", "append", task, "review_findings", '"field: hci"')[0], 0)
        self.assertEqual(self.cli("step", "fail", task, "rubric", "--note", "wrong venue")[0], 0)
        self.assertEqual(self.cli("step", "start", task, "rubric")[0], 0)
        self.assertEqual(self.cli("step", "done", task, "rubric")[0], 2)
        self.assertEqual(self.cli("state", "append", task, "review_findings", '"field: nlp"')[0], 0)
        self.assertEqual(self.cli("step", "done", task, "rubric")[0], 0)
        self.assertEqual(self.cli("step", "start", task, "claims")[0], 0)
        self.assertEqual(self.cli("step", "done", task, "claims")[0], 2)

    @contextlib.contextmanager
    def full(self, task):
        """A disk that ends in the middle of the next line of the log."""
        log = state.task_dir(task) / "events.jsonl"
        with log.open("a") as handle:  # The log gets longer than state.json, so that only the log meets the limit.
            handle.write(json.dumps({"ts": state.now(), "type": "padding", "step": None, "data": {"x": "x " * 10 ** 6}}) + "\n")
        limits = resource.getrlimit(resource.RLIMIT_FSIZE)
        resource.setrlimit(resource.RLIMIT_FSIZE, (log.stat().st_size + 20, limits[1]))
        try:
            yield
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, limits)

    def test_evidence_that_could_not_be_recorded_closes_no_step_and_leaves_the_log_whole(self):
        for label, failure in (("the line cannot be synced", lambda task: self.unsynced()), ("the line is cut short", self.full)):
            with self.subTest(case=label):
                task = self.running("prose-polish", "polish", text="edit")
                record = ("state", "append", task, "modified_files", '"abstract.tex"')
                with failure(task):
                    self.assertEqual(self.cli(*record)[0], 1)
                self.assertEqual((state.get(task)["modified_files"], [event for event in state.events(task) if event["type"] == "state_append"]), ([], []))
                self.assertEqual(self.cli("step", "done", task, "polish")[0], 2)
                self.assertEqual([self.cli(*record), self.cli("step", "done", task, "polish")], [(0, "")] * 2)

    def test_an_edit_needs_a_file_and_a_proposal_needs_a_finding(self):
        for changes, wrong, right in (({"text": "edit"}, ("review_findings", '"checked"'), ("modified_files", '"abstract.tex"')), ({}, ("test_results", '"3 passed"'), ("review_findings", '{"proposed": "..."}'))):
            with self.subTest(reading=changes):
                task = self.running("prose-polish", "polish", **changes)
                self.assertEqual(self.cli("state", "append", task, *wrong)[0], 0)
                self.assertEqual(self.cli("step", "done", task, "polish")[0], 2)
                # Only a step that may edit can say that it changed nothing.
                if not changes:
                    self.assertEqual(self.cli("step", "done", task, "polish", "--no-changes", "--note", "nothing to change")[0], 2)
                self.assertEqual(self.cli("state", "append", task, *right)[0], 0)
                self.assertEqual(self.cli("step", "done", task, "polish")[0], 0)
                self.assertEqual(state.summary(task)["unexpected_edits"], [])

    def test_a_step_that_may_change_no_file_does_not_close_with_a_changed_file_on_record(self):
        for kind, step in (("prose-polish", "polish"), ("paper-review", "figures")):
            task = self.running(kind, step)
            for path, value in (("modified_files", '"main.tex"'), ("review_findings", '"suggested revision"')):
                self.assertEqual(self.cli("state", "append", task, path, value)[0], 0)
            for options in ((), ("--unverified", "--note", "x"), ("--no-changes", "--note", "x")):
                with self.subTest(kind=kind, options=options):
                    code, error = self.cli("step", "done", task, step, *options)
                    self.assertEqual((code, self.status(task, step)), (2, "running"))
                    self.assertIn(f"nstack step fail {task} {step}", error)
            # The next attempt can close, and the report of the edit stays.
            self.assertEqual(self.cli("step", "fail", task, step, "--note", "changed main.tex and undid it")[0], 0)
            self.assertEqual(self.cli("step", "start", task, step, "--force", "--note", "again")[0], 0)
            self.assertEqual(self.cli("state", "append", task, "review_findings", '"suggested revision"')[0], 0)
            self.assertEqual(self.cli("step", "done", task, step)[0], 0)
            self.assertEqual([(x["step"], x["path"]) for x in state.summary(task)["unexpected_edits"]], [(step, "main.tex")])
            self.assertEqual(state.get(task)["modified_files"], ["main.tex"])

    def test_a_step_that_is_named_for_evidence_has_to_be_running(self):
        task = self.task("paper-review")
        for running in ((), ("rubric",), ("claims", "figures")):
            for step in running:
                state.step_transition(task, "start", step, "test", force=True)
            for named in ("", " ", "nothing", "review", *(["rubric"] if "claims" in running else [])):
                with self.subTest(running=running, named=named):
                    self.assertEqual(self.cli("state", "append", task, "modified_files", '"main.tex"', "--step", named)[0], 1)
            if len(running) == 1:
                state.step_transition(task, "done", "rubric", "test", unverified=True)
        self.assertEqual(self.cli("state", "append", task, "modified_files", '"main.tex"')[0], 1)
        self.assertEqual((state.get(task)["modified_files"], state.summary(task)["unexpected_edits"]), ([], []))
        # With the step named, the record holds the step back.
        self.assertEqual(self.cli("state", "append", task, "modified_files", '"main.tex"', "--step", "claims")[0], 0)
        self.assertEqual(self.cli("state", "append", task, "review_findings", '"no issues"', "--step", "claims")[0], 0)
        self.assertEqual(self.cli("step", "done", task, "claims")[0], 2)

    def test_an_edit_outside_any_step_is_unexpected_when_no_step_of_the_plan_edits(self):
        for text, expected in (("propose", ["main.tex"]), ("edit", [])):
            task = self.task("prose-polish", text=text)
            self.assertEqual(self.cli("state", "append", task, "modified_files", '"main.tex"')[0], 0)
            with self.subTest(text=text):
                self.assertEqual([x["path"] for x in state.summary(task)["unexpected_edits"]], expected)

    def test_no_changes_does_not_fit_an_attempt_that_recorded_a_changed_file(self):
        for task, step in ((self.running("prose-polish", "polish", text="edit"), "polish"), (self.engineering(), "implement")):
            if step == "implement":
                state.step_transition(task, "start", step, "test", force=True)
            self.assertEqual(self.cli("state", "append", task, "modified_files", '"main.tex"')[0], 0)
            with self.subTest(step=step):
                self.assertEqual(self.cli("step", "done", task, step, "--no-changes", "--note", "none")[0], 2)
                self.assertEqual(self.status(task, step), "running")
                self.assertEqual(self.cli("step", "done", task, step)[0], 0)

    def test_unverified_with_a_note_still_closes_a_report(self):
        task = self.running("paper-review", "figures")
        self.assertEqual(self.cli("step", "done", task, "figures", "--unverified", "--note", "no PDF")[0], 0)
        self.assertEqual(state.summary(task)["unverified_done"][0]["note"], "no PDF")

    def test_an_engineering_step_keeps_its_rule(self):
        task = self.engineering()
        state.step_transition(task, "start", "verify", "test", force=True)
        self.assertEqual(self.cli("step", "done", task, "verify")[0], 2)
        self.cli("state", "append", task, "test_results", "null")
        self.assertEqual(self.cli("step", "done", task, "verify")[0], 0)


class ReplanTests(SafeguardCase):
    REQUEST = "Polish the letter"

    def save(self, *options, kind="prose-polish", request=REQUEST, **changes):
        reading = ("--reading", json.dumps(least(kind, **changes))) if kind in WRITING_TYPES else ()
        code, out, error = WritingCase.cli(self, "plan", request, "--type", kind, *reading, *options, "--json")
        return code, json.loads(out).get("task_id") if out else None, error

    def test_the_same_request_is_not_saved_twice_while_the_first_task_can_run(self):
        _, first, _ = self.save(text="edit")
        code, task, error = self.save()
        self.assertEqual((code, task), (2, None))
        self.assertIn(f"Add --supersedes {first} ", error)
        self.assertEqual([x["task_id"] for x in state.list_tasks()], [first])
        # A correction can also change the type, to another writing type or to an engineering type.
        self.assertEqual(self.save(kind="paper-draft")[0], 2)
        self.assertEqual(self.save(kind="feature")[0], 2)
        self.assertEqual(self.save("--no-save")[0], 0)
        self.assertEqual(self.save(request="Polish the other letter")[0], 0)

    def test_a_writing_plan_also_replaces_an_engineering_plan_of_the_same_request(self):
        _, first, _ = self.save(kind="feature")
        code, task, error = self.save()
        self.assertEqual((code, task), (2, None))
        self.assertIn(f"Add --supersedes {first} ", error)
        code, second, _ = self.save("--supersedes", first)
        self.assertEqual((code, state.get(first)["status"], state.get(second)["supersedes"]), (0, "closed", first))

    def test_a_superseded_task_cannot_run_again(self):
        self.install(*WRITING)
        _, wrong, _ = self.save(text="edit", language="ja", use=["yomiyasu"])
        code, right, _ = self.save("--supersedes", wrong, language="ja", refuse=["yomiyasu"])
        self.assertEqual((code, state.get(right)["supersedes"]), (0, wrong))
        step = self.saved(right, "polish")
        self.assertEqual((step["owner"], step["side_effects"]), ("builtin.write", []))
        self.assertEqual((state.get(wrong)["status"], state.summary(wrong)["next_step"]), ("closed", None))
        for command in (("step", "start", wrong, "polish"), ("step", "start", wrong, "polish", "--force", "--note", "x"), ("step", "skip", wrong, "polish"), ("reopen", wrong, "--reason", "x")):
            with self.subTest(command=command[:2]):
                code, error = self.cli(*command)
                self.assertEqual(code, 2)
                self.assertIn("replaced by a later plan", error)
        self.assertEqual(self.status(wrong, "polish"), "pending")
        self.assertEqual(self.cli("step", "start", right, "polish")[0], 0)

    def test_a_refused_plan_leaves_the_old_task_alone(self):
        _, first, _ = self.save()
        self.assertEqual(self.save("--supersedes", first, text="maybe")[0], 1)
        self.assertEqual(self.save("--supersedes", "20260101-000000-abcdef")[0], 1)
        self.assertEqual(self.save("--supersedes", first, "--no-save")[0], 0)
        self.assertEqual(state.get(first)["status"], "active")
        self.assertEqual([x["task_id"] for x in state.list_tasks()], [first])

    def test_a_task_that_is_over_is_not_in_the_way(self):
        for finish in (lambda task: state.close(task, "sent"), lambda task: state.step_transition(task, "skip", "polish")):
            _, first, _ = self.save()
            finish(first)
        self.assertEqual(self.save()[0], 0)

    def test_two_tasks_of_the_older_types_can_share_a_request(self):
        for _ in range(2):
            self.assertEqual(self.save(kind="feature")[0], 0)

    def test_a_child_task_is_replaced_under_the_same_parent(self):
        parent = self.engineering()
        _, first, _ = self.save("--child-of", parent, "--step", "implement")
        self.assertEqual(self.save("--child-of", parent, "--step", "implement", "--supersedes", parent)[0], 1)
        code, second, error = self.save("--child-of", parent, "--step", "implement", "--supersedes", first)
        self.assertEqual((code, error), (0, ""))
        self.assertEqual((state.get(first)["status"], state.get(second)["parent_task"]), ("closed", parent))

    def test_a_replacement_that_is_refused_leaves_the_old_task_as_it_was(self):
        parent = self.engineering()
        self.assertEqual(self.cli("close", parent, "--reason", "done")[0], 0)
        _, first, _ = self.save(text="edit")
        for options in (("--child-of", parent, "--step", "implement"), ("--child-of", first, "--step", "polish"), ("--child-of", "20260101-000000-abcdef", "--step", "polish")):
            with self.subTest(options=options):
                code, _, error = self.save("--supersedes", first, *options)
                self.assertIn(code, (1, 2), error)
                self.assertEqual((state.get(first)["status"], state.summary(first)["next_step"]), ("active", "polish"))
        self.assertEqual(self.cli("step", "start", first, "polish")[0], 0)

    def test_a_task_is_replaced_once_and_the_error_names_the_task_that_did_it(self):
        _, first, _ = self.save()
        _, second, _ = self.save("--supersedes", first)
        code, _, error = self.save("--supersedes", first, request="Polish the other letter")
        self.assertEqual(code, 2)
        self.assertIn(f"already replaced by {second}. Add --supersedes {second} ", error)
        code, third, _ = self.save("--supersedes", second)
        self.assertEqual((code, state.get(third)["supersedes"]), (0, second))

    def test_a_closed_task_is_not_reopened_next_to_another_task_for_the_same_request(self):
        _, first, _ = self.save(text="edit")
        self.cli("close", first, "--reason", "correction")
        _, second, _ = self.save()
        code, error = self.cli("reopen", first, "--reason", "resume")
        self.assertEqual(code, 2)
        self.assertIn(f"Task {second} for the same request can still run", error)
        self.assertEqual(state.get(first)["status"], "closed")
        self.cli("close", second, "--reason", "not this one")
        self.assertEqual(self.cli("reopen", first, "--reason", "resume")[0], 0)
        self.assertEqual(self.cli("reopen", second, "--reason", "resume")[0], 2)

    def test_the_same_request_is_told_before_redaction_and_without_the_word_that_calls_nstack(self):
        _, first, _ = self.save(request="Polish the mail for a@example.org")
        self.assertEqual(self.save(request="Polish the mail for b@example.org")[0], 0)
        for same in ("Polish the mail for a@example.org", "/nstack Polish the mail for a@example.org", "$nstack Polish the mail for a@example.org", " $NStack  Polish the mail\nfor a@example.org "):
            with self.subTest(request=same):
                code, _, error = self.save(request=same)
                self.assertEqual(code, 2)
                self.assertIn(first, error)
        # The word is taken off only where a host puts it.
        self.assertEqual(self.save(request="Polish the mail for a@example.org about /nstack")[0], 0)
        self.assertNotIn("example.org", (state.task_dir(first) / "state.json").read_text())

    def test_a_task_of_an_earlier_version_is_compared_by_its_redacted_text(self):
        _, first, _ = self.save(request="$nstack Polish the mail for a@example.org")
        state.mutate(first, lambda s: s.pop("request_id") and None)
        self.assertEqual(self.save(request="Polish the mail for a@example.org")[0], 2)

    def test_the_settings_of_the_user_are_in_the_task_from_the_start(self):
        (self.state / "config.toml").write_text("[execution]\nauto_push = true\n[budget]\nmax_tokens = 5\n")
        _, task, _ = self.save()
        item = state.get(task)
        self.assertEqual((item["approvals"]["push"]["by"], item["approvals"]["push"]["note"]), ("config", "execution.auto_push=true"))
        self.assertEqual((item["resource_budget"]["limits"]["max_tokens"], item["resource_budget"]["used"]), (5, {}))
        self.assertIn("tokens", item["resource_budget"]["unmeasured"])
        self.assertEqual([event["type"] for event in state.events(task)], ["created", "approval"])


class OneStepTests(SafeguardCase):
    """Replacing a task is one step, whoever else plans at the same time and wherever it stops."""

    REQUEST = "Polish the letter"

    def reading(self, text):
        return json.dumps(least("prose-polish", text=text))

    def store(self, text="edit", old=None, request=REQUEST):
        return state.save({**self.plan("prose-polish", request, text=text), "supersedes": old}, request)["task_id"]

    def runnable(self):
        return [task for task in state.every() if self.cli("step", "start", task, "polish")[0] == 0]

    def test_one_of_six_plans_started_at_once_can_run(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}

        def plan(text, *options):
            return subprocess.run([sys.executable, "-m", "nstack.cli", "plan", self.REQUEST, "--type", "prose-polish", "--reading", self.reading(text), *options], cwd=self.project, env=env, capture_output=True, text=True).returncode

        for turn in range(3):
            for replaces in (False, True):
                with self.subTest(turn=turn, replaces=replaces):
                    options = ("--supersedes", self.store()) if replaces else ()
                    with ThreadPoolExecutor(6) as pool:
                        codes = list(pool.map(lambda text: plan(text, *options), ["edit", "propose"] * 3))
                    self.assertEqual(sorted(codes), [0, 2, 2, 2, 2, 2])
                    running, = self.runnable()
                    state.close(running, "next turn")

    def test_nothing_else_is_saved_or_reopened_between_the_check_and_the_change(self):
        closed = self.store()
        state.close(closed, "wrong")
        real = state.rivals

        def slow(*args):
            found = real(*args)
            time.sleep(0.2)
            return found

        def attempt(work):
            try:
                return bool(work())
            except ValueError:
                return False

        with patch.object(state, "rivals", side_effect=slow), ThreadPoolExecutor(4) as pool:
            done = list(pool.map(attempt, [self.store, lambda: state.reopen(closed, "again"), lambda: self.store("propose"), lambda: state.reopen(closed, "again")]))
        self.assertEqual(done.count(True), 1)
        self.assertEqual(len(self.runnable()), 1)

    def test_a_task_that_could_not_be_saved_replaces_nothing(self):
        old = self.store()
        for label, failure in (("the state cannot be written", patch.object(state, "_write", side_effect=OSError("disk full"))), ("the event cannot be synced", self.unsynced())):
            with self.subTest(case=label):
                with failure, self.assertRaises(OSError):
                    self.store("propose", old)
                self.assertEqual(([path.name for path in (self.state / "tasks").iterdir()], state.get(old)["status"]), ([old], "active"))
        self.assertEqual(self.runnable(), [old])

    def test_the_old_task_is_replaced_as_soon_as_the_new_one_is_saved(self):
        old = self.store()
        # The process stops after the new task is written and before the old one is closed.
        with patch.object(state, "mutate", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.store("propose", old)
        self.assertEqual(state.get(old)["status"], "active")
        new, = set(state.every()) - {old}
        self.assertEqual(self.runnable(), [new])
        self.assertEqual(self.cli("reopen", old, "--reason", "x")[0], 2)


if __name__ == "__main__":
    unittest.main()
