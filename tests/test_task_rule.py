"""The one rule for which task may work: every command that works asks it, and a writing child edits only what the step of its parent may edit."""
import itertools
import json
import subprocess
import unittest

from nstack import cli, router, state
from nstack.classify import WRITING_TYPES
from tests.writing_fixtures import WRITING, WritingCase, least

TASK, STEP, CANDIDATE, FOLDER = "TASK", "STEP", "CANDIDATE", "FOLDER"
# How each command that starts, schedules or performs something is called for a task.
WORKS = {
    ("step", "start"): (TASK, STEP),
    ("step", "done"): (TASK, STEP),
    ("step", "fail"): (TASK, STEP),
    ("step", "skip"): (TASK, STEP),
    ("gate", "check"): (TASK, STEP),
    ("approve",): (TASK, "push", "--by", "user"),
    ("parallel", "waves"): (TASK,),
    ("worktree", "add"): (TASK, STEP),
    ("lock", "acquire"): ("gpu:0", "--task", TASK),
    ("research", "init"): (TASK, "--dir", FOLDER),
    ("research", "freeze"): (TASK,),
    ("research", "trial"): (TASK, "--hypothesis", "h", "--phase", "exploratory", "--split", "dev", "--metric", "1"),
    ("research", "confirm"): (TASK, "--metric", "1"),
    ("research", "repro"): (TASK,),
    ("memory", "approve"): (TASK, CANDIDATE, "--by", "user"),
    ("memory", "commit"): (TASK, CANDIDATE),
    ("plan",): ("Polish its first line", "--type", "prose-polish", "--reading", json.dumps(least("prose-polish")), "--child-of", TASK, "--step", STEP),
}
# The commands that show a task, keep a record of it or clean up.
OPEN = {
    ("show",): (TASK,),
    ("resume",): (TASK,),
    ("status",): (),
    ("state", "get"): (TASK, "status"),
    ("state", "summary"): (TASK,),
    ("state", "set"): (TASK, "constraints", '["x"]'),
    ("state", "append"): (TASK, "modified_files", '"main.tex"'),
    ("checkpoint",): (TASK,),
    ("budget", "record"): (TASK, "tokens=1"),
    ("budget", "check"): (TASK,),
    ("memory", "propose"): (TASK, "--kind", "lesson", "--title", "x", "--body", "y", "--source", "z"),
    ("memory", "recall"): (TASK, "x"),
    ("worktree", "list"): (TASK,),
    ("close",): (TASK, "--reason", "x"),
}
# These only read the records of an experiment, remove a worktree, reopen a task (which has its own tests) or have no task.
OTHERS = {("research", "validate"), ("research", "verify-frozen"), ("research", "summary"), ("worktree", "remove"), ("reopen",), ("classify",), ("registry", "list"), ("registry", "show"), ("registry", "validate"),
          ("install",), ("uninstall",), ("doctor",), ("memory", "status"), ("memory", "forget"), ("lock", "release"), ("lock", "status"), ("retro",)}


class RuleCase(WritingCase):
    def setUp(self):
        super().setUp()
        self.install(*WRITING)
        self.found, self.numbers = self.detect(), itertools.count()
        calls = self.root / "calls"
        stub = self.root / "no-gbrain"
        stub.write_text(f'#!/bin/sh\necho "$2" >> {calls}\nif [ "$2" = get_page ]; then echo \'{{"error": {{"code": "page_not_found"}}}}\'; exit 1; fi\necho \'{{"revision": "r"}}\'\n')
        stub.chmod(0o755)
        self.calls = lambda: calls.read_text().split() if calls.exists() else []

    def cli(self, *args):
        code, _, error = super().cli(*args)
        return code, error

    def task(self, kind="prose-polish", request=None, old=None, **changes):
        request = request or f"Polish letter {next(self.numbers)}"
        return state.save({**self.plan(kind, request, found=self.found, **changes), "supersedes": old}, request)["task_id"]

    def child(self, parent, step, kind="prose-polish", request=None, **changes):
        """The exit code, the id and the error of a child that the command line plans."""
        request = request or f"Polish line {next(self.numbers)}"
        given = ("--reading", json.dumps(least(kind, **changes), ensure_ascii=False)) if kind in WRITING_TYPES else ()
        code, out, error = WritingCase.cli(self, "plan", request, "--type", kind, *given, "--child-of", parent, "--step", step, "--json")
        return code, json.loads(out)["task_id"] if not code else None, error

    def call(self, command, arguments, task, step="polish"):
        names = {TASK: task, STEP: step, CANDIDATE: self.candidate(task), FOLDER: str(self.root / "experiment")}
        return self.cli(*command, *(names.get(x, x) for x in arguments))

    def candidate(self, task):
        return next((x["id"] for x in state.get(task).get("memory_candidates", [])), "none")

    def replaced(self):
        task = self.task(text="edit")
        self.assertEqual(self.cli("memory", "propose", task, "--kind", "lesson", "--title", "x", "--body", "y", "--source", "z")[0], 0)
        self.assertEqual(self.cli("memory", "approve", task, self.candidate(task), "--by", "user")[0], 0)
        self.task(old=task)
        return task


class EveryCommandTests(RuleCase):
    def commands(self, parser=None, path=()):
        for action in (parser or cli.parser())._actions:
            for name, child in action.choices.items() if isinstance(action.choices, dict) else ():
                yield from list(self.commands(child, (*path, name))) or [(*path, name)]

    def test_each_command_is_known_to_work_or_not_to(self):
        lists = [set(WORKS), set(OPEN), OTHERS]
        self.assertEqual(sorted(self.commands()), sorted(set().union(*lists)))
        self.assertEqual(sum(map(len, lists)), len(set().union(*lists)))

    def test_no_command_works_for_a_task_that_may_not(self):
        def unread(**reading):
            task = self.task(text="edit")
            state.mutate(task, lambda s: s.update(reading={**s["reading"], **reading} if reading else None))
            if reading:
                state.mutate(task, lambda s: s["reading"].pop("ruled_out") and None)
            return task

        def child_of(change):
            parent = self.task(text="edit")
            task = self.child(parent, "polish")[1]
            change(parent)
            return task

        cases = {
            "replaced": (self.replaced, "was replaced by a later plan"),
            # cdfd9c7 saved no reading, and f592313 saved one with fewer fields.
            "without a reading": (unread, "without the reading that this one checks"),
            "with an older reading": (lambda: unread(text="edit"), "without the reading that this one checks"),
            "child of a replaced task": (lambda: child_of(lambda parent: self.task(old=parent)), "was replaced by a later plan"),
            "child of a step that is over": (lambda: child_of(lambda parent: state.step_transition(parent, "skip", "polish")), "of the parent task is over"),
        }
        for label, (make, reason) in cases.items():
            task = make()
            before = (state.task_dir(task) / "state.json").read_bytes()
            for command, arguments in WORKS.items():
                with self.subTest(task=label, command=command):
                    code, error = self.call(command, arguments, task)
                    self.assertEqual(code, 2)
                    self.assertIn(reason, error)
                    self.assertEqual((state.task_dir(task) / "state.json").read_bytes(), before)
            with self.subTest(task=label):
                self.assertNotIn("put_page", self.calls())
                self.assertFalse((self.root / "experiment").exists())
                shown = state.summary(task)
                self.assertIsNone(shown["next_step"])
                self.assertIn(reason, shown["cannot_run"])
                self.assertEqual(self.cli("reopen", task, "--reason", "x")[0], 2)
            for command, arguments in OPEN.items():
                with self.subTest(task=label, command=command):
                    self.assertEqual(self.call(command, arguments, task)[0], 0)

    def test_a_task_that_is_blocked_or_closed_works_again_only_after_it_is_reopened(self):
        for status, reason in (("closed", None), ("blocked", {"kind": "failures", "step": "polish"}), ("blocked", {"kind": "budget", "step": "polish"})):
            task = self.task(text="edit")
            state.mutate(task, lambda s: s.update(status=status, block_reason=reason))
            for command, arguments in WORKS.items():
                # An approval and its check make sense for a blocked task, because they can lead out of the block.
                if status == "blocked" and command in (("approve",), ("gate", "check"), ("memory", "approve")):
                    continue
                with self.subTest(status=status, reason=reason, command=command):
                    code, error = self.call(command, arguments, task)
                    self.assertEqual(code, 2 if command == ("plan",) else 1)
                    self.assertIn(f"run nstack reopen {task} --reason R", error)
            self.assertEqual(state.get(task)["status"], status)
            self.assertEqual(self.cli("reopen", task, "--reason", "again")[0], 0)
            self.assertEqual(self.call(("parallel", "waves"), (TASK,), task)[0], 0)
            state.close(task, "next case")

    def test_the_same_commands_work_for_a_task_that_may(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        task = self.task(text="edit")
        self.cli("memory", "propose", task, "--kind", "lesson", "--title", "x", "--body", "y", "--source", "z")
        for command in (("gate", "check"), ("approve",), ("parallel", "waves"), ("worktree", "add"), ("lock", "acquire"), ("research", "init"), ("memory", "approve"), ("memory", "commit"), ("plan",), ("step", "start")):
            with self.subTest(command=command):
                self.assertEqual(self.call(command, WORKS[command], task), (0, ""))
        self.assertIn("put_page", self.calls())
        self.assertTrue((self.root / "experiment/experiment.toml").exists())

    def test_a_lease_for_a_label_that_is_no_task_needs_no_task(self):
        self.assertEqual(self.cli("lock", "acquire", "gpu:1", "--task", "training by hand")[0], 0)

    def test_a_memory_is_written_only_with_the_users_recorded_approval(self):
        task = self.task(text="edit")
        self.cli("memory", "propose", task, "--kind", "lesson", "--title", "x", "--body", "y", "--source", "z")
        commit = lambda: json.loads(WritingCase.cli(self, "memory", "commit", task, self.candidate(task), "--json")[1])
        self.assertEqual(commit(), {"available": False, "reason": "candidate requires approval"})
        # An approval by the agent, or a candidate that an earlier version marked as approved, is not the user's.
        self.assertEqual(self.cli("approve", task, "memory_write", "--by", "agent")[0], 0)
        state.mutate(task, lambda s: s["memory_candidates"][0].update(status="approved"))
        self.assertEqual(commit(), {"available": False, "reason": "candidate requires approval"})
        self.assertNotIn("put_page", self.calls())
        self.assertEqual(self.cli("memory", "approve", task, self.candidate(task), "--by", "user")[0], 0)
        self.assertEqual(state.get(task)["approvals"]["memory_write"]["by"], "user")
        self.assertTrue(commit()["available"])


class ChildTests(RuleCase):
    def test_a_child_edits_only_what_the_step_of_its_parent_may_edit(self):
        everything = {"text": "edit", "polish": "edit", "figures": "design", "language": "ja", "use": ["yomiyasu"]}
        cases = (
            ("prose-polish", {}, "polish", "prose-polish", {}, True),
            ("prose-polish", {}, "polish", "prose-polish", {"text": "edit"}, False),
            ("prose-polish", {"text": "edit"}, "polish", "prose-polish", {"text": "edit"}, True),
            ("paper-review", {}, "review", "paper-review", {}, True),
            ("paper-review", {}, "review", "prose-polish", {"text": "edit"}, False),
            # Each grant of the parent reaches only the same kind of edit in the child.
            ("paper-draft", everything, "draft", "paper-draft", {"text": "edit"}, True),
            ("paper-draft", everything, "draft", "prose-polish", {"text": "edit"}, False),
            ("paper-draft", everything, "draft", "paper-figures", {"figures": "design"}, False),
            ("paper-draft", everything, "polish", "prose-polish", {"text": "edit"}, True),
            ("paper-draft", everything, "polish", "paper-draft", {"text": "edit"}, False),
            ("paper-draft", everything, "figure_design", "paper-figures", {"figures": "design"}, True),
            ("paper-revision", {"manuscript": "revise"}, "revise", "paper-revision", {"manuscript": "revise"}, True),
            ("paper-revision", {"manuscript": "revise"}, "revise", "paper-revision", {"manuscript": "revise", "figures": "design"}, False),
            # The rebuild mode is a permission of its own, and it covers an edit in place.
            ("prose-polish", {"text": "edit"}, "polish", "prose-polish", {"text": "rebuild", "use": ["humanizer_academic"]}, False),
            ("prose-polish", {"text": "rebuild", "use": ["humanizer_academic"]}, "polish", "prose-polish", {"text": "rebuild", "use": ["humanizer_academic"]}, True),
            ("prose-polish", {"text": "rebuild", "use": ["humanizer_academic"]}, "polish", "prose-polish", {"text": "edit"}, True),
        )
        for above, said, step, kind, changes, allowed in cases:
            with self.subTest(parent=above, reading=said, step=step, child=kind, says=changes):
                parent = self.task(above, **said)
                code, task, error = self.child(parent, step, kind, **changes)
                self.assertEqual(code, 0 if allowed else 2, error)
                if not allowed:
                    self.assertIn(f"step {step} of its parent does not allow this edit", error)
                    self.assertEqual(WritingCase.cli(self, "plan", "Polish its first line", "--no-save", "--type", kind, "--reading", json.dumps(least(kind, **changes)), "--child-of", parent, "--step", step)[0], 2)
                state.close(parent, "next case")

    def test_an_engineering_parent_allows_no_edit_in_a_step_that_is_read_only(self):
        def parent(kind):
            return state.save(router.build_plan("Look at the paper pipeline", None, self.found, "claude", {"type": kind, "state_root": self.state}), "Look at the paper pipeline")["task_id"]

        self.assertEqual(self.child(parent("feature"), "implement", text="edit")[0], 0)
        review = parent("review-only")
        code, _, error = self.child(review, "review", text="edit")
        self.assertEqual(code, 2)
        self.assertIn("step review of its parent does not allow this edit", error)
        self.assertEqual(self.child(review, "review")[0], 0)

    def test_an_engineering_child_cannot_keep_to_the_limits_of_a_writing_parent(self):
        parent = self.task(text="edit")
        for kind in ("feature", "review-only"):
            code, _, error = self.child(parent, "polish", kind)
            with self.subTest(kind=kind):
                self.assertEqual(code, 2)
                self.assertIn("cannot keep to the limits of a writing task", error)

    def test_a_child_does_not_repeat_the_request_of_its_parent(self):
        parent = self.task(request="Polish the letter")
        code, _, error = self.child(parent, "polish", request="/nstack Polish the letter")
        self.assertEqual(code, 2)
        self.assertIn("A child needs a request of its own", error)

    def test_the_limits_and_the_refused_skills_of_a_parent_hold_for_its_child(self):
        request = "Polish the abstract. Don’t touch Fig. 2 or its caption. No humanizer_academic."
        limits = ["Don’t touch Fig.", "No humanizer_academic."]
        parent = self.task(request=request, text="edit", document="paper", language="en", refuse=["humanizer_academic"], limits=limits)
        code, task, error = self.child(parent, "polish", text="edit", document="paper", language="en")
        self.assertEqual((code, error), (0, ""))
        step = state.get(task)["selected_skills"][0]
        self.assertEqual(step["owner"], "wstack.paper-writing.write")
        self.assertIn('The user set these limits: "Don’t touch Fig." in "Don’t touch Fig. 2 or its caption"; "No humanizer_academic.".', step["brief"])
        state.close(task, "next case")
        code, _, error = self.child(parent, "polish", document="paper", language="en", use=["humanizer_academic"])
        self.assertEqual(code, 1)
        self.assertIn("the parent task rules out humanizer_academic", error)
        nothing = self.task(request="Polish the note", refuse="all")
        self.assertEqual(self.child(nothing, "polish", language="en", use=["humanizer"])[0], 1)
        self.assertEqual(state.get(self.child(nothing, "polish", language="en")[1])["selected_skills"][0]["owner"], "builtin.write")

    def test_a_child_needs_a_step_that_can_still_run(self):
        parent = self.task("paper-draft", text="edit")
        code, _, error = self.child(parent, "polish")
        self.assertEqual(code, 2)
        self.assertIn("Step polish of the parent task is skipped", error)
        state.step_transition(parent, "start", "rubric")
        state.step_transition(parent, "done", "rubric", "test", unverified=True)
        self.assertEqual(self.child(parent, "rubric")[0], 2)
        self.assertEqual(self.child(parent, "claims")[0], 0)

    def test_a_child_stops_with_its_parent_and_goes_on_with_it(self):
        parent = self.task(text="edit")
        child = self.child(parent, "polish")[1]
        state.close(parent, "later")
        code, error = self.cli("step", "start", child, "polish")
        self.assertEqual(code, 1)
        self.assertIn(f"Task {parent} is closed", error)
        self.assertEqual(self.cli("reopen", parent, "--reason", "now")[0], 0)
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 0)

    def test_a_replaced_parent_takes_its_children_with_it(self):
        parent = self.task(text="edit")
        child = self.child(parent, "polish")[1]
        self.task(old=parent)
        self.assertEqual([state.get(x)["status"] for x in (parent, child)], ["closed", "closed"])
        self.assertEqual(self.cli("reopen", child, "--reason", "x")[0], 2)
        # A child that is still written as active, because the process stopped before it closed it, is replaced too.
        state.mutate(child, lambda s: s.update(status="active"))
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 2)

    def test_a_step_gets_no_second_child_from_reopening_the_first(self):
        parent = self.task(text="edit")
        first = self.child(parent, "polish")[1]
        state.close(first, "wrong")
        self.assertEqual(self.child(parent, "polish", request="Polish its last line")[0], 0)
        code, error = self.cli("reopen", first, "--reason", "x")
        self.assertEqual(code, 2)
        self.assertIn("already has an active or blocked child", error)


if __name__ == "__main__":
    unittest.main()
