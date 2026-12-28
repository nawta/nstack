"""The one rule for which task may work: every command that works asks it, and a writing child edits only what the step of its parent may edit."""
import contextlib
import itertools
import json
import os
import stat
import subprocess
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple
from unittest.mock import patch

from nstack import cli, parallel, router, state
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


# The commands of WORKS that can write in the project: the files of an experiment, or a worktree and its branch. The leases of `lock` are in the home folder.
WRITES_FILES = {("worktree", "add"), *(command for command in WORKS if command[0] == "research")}
SPEC = """question = "q"
hypotheses = ["h"]
baselines = ["b"]
stop_rule = "s"
metric = {name = "m", direction = "maximize", definition = "d"}
splits = {train = "a", dev = "b", test = "c", test_locked = true}
statistics = {test = "", alpha = 0.05, correction = "", min_effect = "", power_note = ""}
budget = {gpu_hours = 0, max_trials = 20, wall_minutes = 1}
evaluator = {files = ["%s"]}
"""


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

    def replace(self, old, request, *options, kind="prose-polish", **changes):
        """The exit code, the id and the error of a plan that the command line saves in the place of another."""
        code, out, error = WritingCase.cli(self, "plan", request, "--type", kind, "--reading", json.dumps(least(kind, **changes), ensure_ascii=False), "--supersedes", old, *options, "--json")
        return code, json.loads(out).get("task_id") if out else None, error

    def call(self, command, arguments, task, step="polish"):
        names = {TASK: task, STEP: step, CANDIDATE: self.candidate(task), FOLDER: str(self.folder(task))}
        return self.cli(*command, *(names.get(x, x) for x in arguments))

    def folder(self, task):
        return self.root / "experiment" / task

    @contextlib.contextmanager
    def unsearchable(self, folder):
        if os.geteuid() == 0:
            self.skipTest("root searches every folder")
        mode = stat.S_IMODE(folder.stat().st_mode)
        folder.chmod(0)
        try:
            yield
        finally:
            folder.chmod(mode)

    def repository(self):
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", str(self.root), *args], check=True)

    def experiment(self, task, frozen=True):
        """Give a task an experiment that is ready for its next command."""
        self.assertEqual(self.call(("research", "init"), WORKS["research", "init"], task), (0, ""))
        (self.folder(task) / "eval.py").write_text("SCORE = 1\n")
        (self.folder(task) / "experiment.toml").write_text(SPEC % (self.folder(task) / "eval.py"))
        if frozen:
            self.assertEqual(self.cli("research", "freeze", task), (0, ""))

    def candidate(self, task):
        return next((x["id"] for x in state.get(task).get("memory_candidates", [])), "none")

    def engineering(self, kind, request=None, **owners):
        request = request or f"Look at pipeline {next(self.numbers)}"
        plan = router.build_plan(request, None, self.found, "claude", {"type": kind, "state_root": self.state})
        for step, owner in owners.items():
            self.step(plan, step)["owner"] = owner
        return state.save(plan, request)["task_id"]

    def ready(self, command):
        """A task for which this command succeeds."""
        task = self.engineering("research") if command[0] == "research" else self.task(text="edit")
        self.assertEqual(self.cli("memory", "propose", task, "--kind", "lesson", "--title", "x", "--body", "y", "--source", "z")[0], 0)
        if command == ("memory", "commit"):
            self.assertEqual(self.cli("memory", "approve", task, self.candidate(task), "--by", "user")[0], 0)
        if command in (("step", "done"), ("step", "fail")):
            self.assertEqual(self.cli("step", "start", task, "polish")[0], 0)
            self.assertEqual(self.cli("state", "append", task, "modified_files", '"main.tex"')[0], 0)
        if command[0] == "research" and command[1] != "init":
            self.experiment(task, frozen=command[1] in ("trial", "confirm"))
        if command == ("research", "confirm"):
            self.assertEqual(self.cli("approve", task, "final_test_set", "--by", "user")[0], 0)
        if command == ("worktree", "remove"):
            self.assertEqual(self.cli("worktree", "add", task, "polish")[0], 0)
        if command == ("budget", "check"):
            state.mutate(task, lambda s: s["resource_budget"].update(limits={"max_tokens": 1}, used={"tokens": 2}))
        if command == ("reopen",):
            state.close(task, "x")
        return task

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
        def older(change, task=None):
            """A task as a version with other rules left it."""
            task = task or self.task(text="edit")
            state.mutate(task, change)
            return task

        def older_with_a_parent():
            parent = self.task(text="edit")
            task = self.child(parent, "polish", text="edit")[1]
            for name in (parent, task):
                older(lambda s: s.pop("rules") and None, name)
            return task

        def child_of(change):
            parent = self.task(text="edit")
            task = self.child(parent, "polish")[1]
            change(parent)
            return task

        cases = {
            "replaced": (self.replaced, "was replaced by a later plan"),
            # cdfd9c7 saved no reading, and up to 2527d69 no task says which rules checked it.
            "without a reading": (lambda: older(lambda s: s.update(rules=None, reading=None)), "was checked by other rules"),
            "of an earlier version": (lambda: older(lambda s: s.pop("rules") and None), "was checked by other rules"),
            # Its figure steps could draw with a skill that no reading of its time could refuse, and it could give a paper to humanizer_academic unasked.
            "of the first numbered rules": (lambda: older(lambda s: s.update(rules=1)), "was checked by other rules"),
            # Its invocations say nothing about panel.py, which the modes of its time did not have.
            "of the second numbered rules": (lambda: older(lambda s: s.update(rules=2)), "was checked by other rules"),
            # It sends a paper with a command that named no reviewer, and its approval named three services.
            "of the third numbered rules": (lambda: older(lambda s: s.update(rules=3)), "was checked by other rules"),
            # It asks for a copy of a PDF without the marks on it, whose pages then show what the marks covered.
            "of the fourth numbered rules": (lambda: older(lambda s: s.update(rules=4)), "was checked by other rules"),
            # It prints a PDF with marks to a new PDF and looks at no picture of it, where a mark that did not print shows what it covered.
            "of the fifth numbered rules": (lambda: older(lambda s: s.update(rules=5)), "was checked by other rules"),
            # It has a user who refused paper-writing run a script of that skill, and it says how to send the paper in a step that it skips.
            "of the sixth numbered rules": (lambda: older(lambda s: s.update(rules=6)), "was checked by other rules"),
            # It asks the user about a text without naming its comments, and calls a sign no finding where a note in a comment is one too.
            "of the seventh numbered rules": (lambda: older(lambda s: s.update(rules=7)), "was checked by other rules"),
            # It can hold a yes from before its child changed the text.
            "of the eighth numbered rules": (lambda: older(lambda s: s.update(rules=8)), "was checked by other rules"),
            "of the ninth numbered rules": (lambda: older(lambda s: s.update(rules=9)), "was checked by other rules"),
            "of the tenth numbered rules": (lambda: older(lambda s: s.update(rules=10)), "was checked by other rules"),
            "of a later version": (lambda: older(lambda s: s.update(rules=s["rules"] + 1)), "was checked by other rules"),
            "child of an earlier version": (older_with_a_parent, "was checked by other rules"),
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

    def test_a_family_that_other_rules_checked_is_planned_again_from_the_parent_on(self):
        parent = self.task(request="Polish the letter", target="abstract.tex", text="edit")
        child = self.child(parent, "polish", request="Polish line 1", target="abstract.tex", text="edit")[1]
        for name in (parent, child):
            state.mutate(name, lambda s: s.pop("rules") and None)
        self.assertIn(f"Plan its request again with --supersedes {parent}, and then the requests of its children", state.summary(child)["cannot_run"])
        self.assertEqual(self.replace(child, "Polish line 1", target="appendix.tex", text="edit")[0], 2)
        code, again, error = self.replace(parent, "Polish the letter", target="abstract.tex", text="edit")
        self.assertEqual((code, error, state.get(child)["status"]), (0, "", "closed"))
        self.assertEqual(self.child(again, "polish", request="Polish line 1", target="appendix.tex", text="edit")[0], 2)
        code, child, error = self.child(again, "polish", request="Polish line 1", target="abstract.tex", text="edit")
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(self.cli("step", "start", child, "polish"), (0, ""))
        # An engineering plan has no reading, so these rules say nothing about it.
        task = self.engineering("feature")
        self.assertIsNone(state.get(task)["rules"])
        state.mutate(task, lambda s: s.pop("rules"))
        self.assertIsNone(state.summary(task)["cannot_run"])

    def test_an_edit_that_the_stored_reading_does_not_allow_does_not_start(self):
        self.repository()
        for kind, field, value, step in (("prose-polish", "text", "edit", "polish"), ("paper-draft", "text", "edit", "draft"), ("paper-draft", "polish", "edit", "polish"), ("paper-figures", "figures", "design", "design"), ("paper-revision", "manuscript", "revise", "revise")):
            task = self.task(kind, refuse="all", **{field: value})
            state.mutate(task, lambda s: s["reading"].update({field: "propose"}) or s["step_status"].update({name: "skipped" for name in s["step_status"] if name != step}))
            with self.subTest(kind=kind, step=step):
                code, error = self.cli("step", "start", task, step, "--force", "--note", "x")
                self.assertEqual(code, 2)
                self.assertIn(f"Step {step} would edit files, and the reading of the task does not allow it", error)
                self.assertEqual(self.cli("worktree", "add", task, step)[0], 2)
                state.mutate(task, lambda s: s["reading"].update({field: value}))
                self.assertEqual(self.cli("step", "start", task, step), (0, ""))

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
        self.repository()
        task = self.task(text="edit")
        self.cli("memory", "propose", task, "--kind", "lesson", "--title", "x", "--body", "y", "--source", "z")
        for command in (("gate", "check"), ("approve",), ("parallel", "waves"), ("worktree", "add"), ("lock", "acquire"), ("memory", "approve"), ("memory", "commit"), ("plan",), ("step", "start")):
            with self.subTest(command=command):
                self.assertEqual(self.call(command, WORKS[command], task), (0, ""))
        self.assertIn("put_page", self.calls())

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


class WaitTests(RuleCase):
    """A command that waits asks the rule again after the wait, under the lock that replacing and closing a task take."""

    def setUp(self):
        super().setUp()
        self.repository()

    def written(self, task):
        """What the commands write: the record of the task apart from what ends it, its children, the memories and every file outside the state directory."""
        record = {key: value for key, value in state.get(task).items() if key not in ("status", "updated_at")}
        events = [event for event in state.events(task) if event["type"] not in ("superseded", "closed")]
        children = [name for name, item in state.every().items() if item["parent_task"] == task]
        files = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file() and self.state not in path.parents and path.name != "calls"}
        return record, events, children, self.calls().count("put_page"), files

    def while_it_waits(self, start, change):
        """Run the change, which takes the lock of the tasks, and start the command before the change writes. Returns what the command answers."""
        flock, write, waits, answers = state.flock, state._write, threading.Event(), []

        def tell(path, *rest):
            if path.name == "tasks.lock" and threading.current_thread() is not threading.main_thread():
                waits.set()
            return flock(path, *rest)

        def write_late(*args):
            if threading.current_thread() is threading.main_thread() and not answers:
                answers.append(pool.submit(start))
                self.assertTrue(waits.wait(10), "the command does not wait for the lock")
            write(*args)

        with ThreadPoolExecutor(1) as pool, patch.object(state, "flock", tell), patch.object(state, "_write", write_late):
            change()
        return answers[0].result()

    def test_a_command_that_waited_writes_nothing_for_a_task_that_may_no_longer_work(self):
        self.cli("lock", "release", "gpu:0")  # A lease that nobody holds is an empty file, and it is there from here on.
        # `parallel waves` writes nothing, and `step fail` ends a running attempt in any task.
        for command in [command for command in WORKS if command not in (("parallel", "waves"), ("step", "fail"))]:
            for change, code in ((lambda task: self.task(old=task), 2), (lambda task: state.close(task, "later"), 2 if command == ("plan",) else 1), (lambda task: self.task(), 0)):
                task = self.ready(command)
                before = self.written(task)
                with self.subTest(command=command, code=code):
                    answer, error = self.while_it_waits(lambda: self.call(command, WORKS[command], task), lambda: change(task))
                    self.assertEqual(answer, code, error)
                    (self.assertNotEqual if code == 0 else self.assertEqual)(self.written(task), before)
                self.cli("lock", "release", "gpu:0")
                if not code:
                    state.close(task, "next case")

    def test_whatever_decides_which_task_may_work_waits_for_the_same_lock(self):
        def exceeded(task): state.mutate(task, lambda s: s["resource_budget"].update(limits={"max_tokens": 1}, used={"tokens": 2}))
        for command, prepare in ((("close", TASK, "--reason", "x"), None), (("reopen", TASK, "--reason", "x"), lambda task: state.close(task, "x")), (("budget", "check", TASK), exceeded),
                                 (("step", "skip", TASK, "polish"), None), (("step", "fail", TASK, "polish"), lambda task: state.step_transition(task, "start", "polish")), (("gate", "check", TASK, "polish"), None)):
            task = self.task(text="edit", document="paper", language="en", **({"use": ["humanizer_academic"]} if command[0] == "gate" else {"refuse": "all"}))
            state.step_transition(task, "skip", "rubric")
            if prepare:
                prepare(task)
            before = state.get(task)
            with self.subTest(command=command):
                self.while_it_waits(lambda: self.cli(*(task if x == TASK else x for x in command)), lambda: self.assertEqual(state.get(self.task())["status"], "active"))
                self.assertNotEqual((state.get(task)["status"], state.get(task)["step_status"]), (before["status"], before["step_status"]))

    def test_a_memory_is_not_written_when_the_task_or_the_candidate_changed_before_the_answer_about_the_page(self):
        asked, go = self.root / "asked", self.root / "go"
        stub = self.root / "no-gbrain"
        stub.write_text(stub.read_text().replace("if [", f"if [ \"$2\" = get_page ]; then touch {asked}; while [ ! -e {go} ]; do sleep 0.02; done; fi\nif [", 1))

        def committed(task): state.mutate(task, lambda s: s["memory_candidates"][0].update(status="committed"))
        for change, code, status, writes in ((lambda task: self.task(old=task), 2, "approved", 0), (lambda task: state.close(task, "later"), 1, "approved", 0), (committed, 0, "committed", 0), (lambda task: None, 0, "committed", 1)):
            task = self.ready(("memory", "commit"))
            for path in (asked, go, self.root / "calls"):
                path.unlink(missing_ok=True)
            with ThreadPoolExecutor(1) as pool:
                answer = pool.submit(self.cli, "memory", "commit", task, self.candidate(task))
                while not asked.exists():
                    time.sleep(0.02)
                change(task)
                go.touch()
            with self.subTest(code=code, writes=writes):
                self.assertEqual((answer.result()[0], self.calls().count("put_page"), state.get(task)["memory_candidates"][0]["status"]), (code, writes, status))

    def test_a_lease_that_was_waited_for_goes_only_to_a_task_that_may_still_work(self):
        for change, code in ((lambda task: self.task(old=task), 2), (lambda task: state.close(task, "later"), 1), (lambda task: None, 0)):
            task, waits, sleep = self.task(text="edit"), threading.Event(), time.sleep
            self.assertEqual(self.cli("lock", "acquire", "gpu:0")[0], 0)
            with ThreadPoolExecutor(1) as pool, patch("nstack.parallel.time.sleep", lambda seconds: (waits.set(), sleep(seconds))):
                answer = pool.submit(self.cli, "lock", "acquire", "gpu:0", "--task", task, "--timeout", "10")
                self.assertTrue(waits.wait(10))
                change(task)
                parallel.lock_release("gpu:0")
            with self.subTest(code=code):
                self.assertEqual(answer.result()[0], code)
                holder = json.loads(WritingCase.cli(self, "lock", "status", "--json")[1])["gpu:0"]
                self.assertEqual((holder["active"], holder["holder"].get("task")), (True, task) if code == 0 else (False, None))
            self.cli("lock", "release", "gpu:0")


class FileTests(RuleCase):
    """A writing task writes in the project only what one of its steps may edit, and a step that is over gets no work."""

    def setUp(self):
        super().setUp()
        self.repository()

    def outside(self):
        """Every file outside the state directory and the home folder, and every branch and worktree of the repository."""
        git = [subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout for args in (["branch", "--list"], ["worktree", "list"])]
        return git, {str(path) for path in self.root.rglob("*") if not {self.state, self.home, self.root / ".git"} & {path, *path.parents} and path.name != "calls"}

    def test_a_task_that_may_change_no_file_writes_none_through_any_command(self):
        def over(action):
            task = self.task(text="edit")
            for one in action:
                state.step_transition(task, one, "polish", "x", unverified=one == "done")
            return task

        before = self.outside()
        for label, make, step in (("a proposal", lambda: self.task(), "polish"), ("a review", lambda: self.task("paper-review"), "rubric"), ("a draft in chat with an audit", lambda: self.task("paper-draft", figures="audit"), "rubric"),
                                  ("an edit that was skipped", lambda: over(["skip"]), "polish"), ("an edit that is done", lambda: over(["start", "done"]), "polish")):
            task = make()
            for command, arguments in {**WORKS, **OPEN}.items():
                with self.subTest(task=label, command=command):
                    code, error = self.call(command, arguments, task, step)
                    if command in WRITES_FILES:
                        self.assertEqual(code, 2)
                        self.assertRegex(error, "may change no file, so it gets no worktree|so it has no work left" if command[0] == "worktree" else "no step of a writing plan runs an experiment")
                    self.assertEqual(self.outside(), before)
                if command == ("close",):
                    self.cli("reopen", task, "--reason", "next case")

    def test_a_grant_reaches_a_worktree_for_its_own_step_and_no_experiment(self):
        for kind, reading, editing in (("prose-polish", {"text": "edit"}, {"polish"}), ("paper-draft", {"text": "edit", "polish": "propose", "figures": "audit"}, {"draft"}),
                                       ("paper-draft", {"polish": "edit", "figures": "design"}, {"polish", "figure_design", "figure_drawing"}), ("paper-figures", {"figures": "design"}, {"design", "draw"}),
                                       ("paper-revision", {"manuscript": "revise", "figures": "propose", "reply": "draft"}, {"revise"}), ("paper-review", {"layout": "yes"}, set())):
            task = self.task(kind, **reading)
            tasks = [task, *(self.child(task, step, kind, **reading)[1] for step in ("polish",) if kind == "prose-polish")]
            for name in tasks:
                for command in WRITES_FILES - {("worktree", "add")}:
                    with self.subTest(kind=kind, reading=reading, child=name != task, command=command):
                        before = self.outside()
                        self.assertEqual(self.call(command, WORKS[command], name)[0], 2)
                        self.assertEqual(self.outside(), before)
                given = {step for step in state.get(name)["step_status"] if self.cli("worktree", "add", name, step)[0] == 0}
                with self.subTest(kind=kind, reading=reading, child=name != task):
                    self.assertEqual((given, set(parallel.worktree_list(name))), (editing, editing))

    def test_the_records_of_an_experiment_can_be_read_after_its_task_is_closed(self):
        task = self.ready(("research", "trial"))
        self.assertEqual(self.call(("research", "trial"), WORKS["research", "trial"], task), (0, ""))
        state.close(task, "done")
        for command in ("validate", "verify-frozen", "summary"):
            with self.subTest(command=command):
                self.assertEqual(self.cli("research", command, task), (0, ""))
        before = {path: path.read_bytes() for path in self.folder(task).iterdir()}
        for command in WRITES_FILES:
            with self.subTest(command=command):
                self.assertEqual(self.call(command, WORKS[command], task)[0], 1)
        self.assertEqual({path: path.read_bytes() for path in self.folder(task).iterdir()}, before)

    def test_an_engineering_task_keeps_its_experiments_and_worktrees(self):
        task = self.engineering("research")
        step = state.next_step(state.get(task))
        self.assertEqual(self.call(("worktree", "add"), WORKS["worktree", "add"], task, step), (0, ""))
        for name, status in state.get(task)["step_status"].items():
            if status == "pending":
                state.step_transition(task, "skip", name)
        self.experiment(task)

    def test_a_step_that_is_over_gets_no_worktree_and_its_gate_blocks_nothing(self):
        def engineering():
            task = self.engineering("feature")
            state.step_transition(task, "skip", "open_pr")
            return task, "open_pr", state.next_step(state.get(task))

        def feedback():
            # The plan skips the step that polishes, and the owner of that step is the paid skill.
            task = self.task(document="paper", text="feedback", language="en", use=["humanizer_academic"])
            self.assertEqual(next(x for x in state.get(task)["selected_skills"] if x["id"] == "polish")["owner"], "wstack.humanizer_academic")
            state.step_transition(task, "skip", "rubric")
            return task, "polish", "polish_feedback"

        def done():
            task = self.task("paper-draft", text="edit")
            state.step_transition(task, "start", "rubric")
            state.step_transition(task, "done", "rubric", "test", unverified=True)
            return task, "rubric", "claims"

        before = self.outside()
        for make, status in ((engineering, "skipped"), (feedback, "skipped"), (done, "done")):
            task, step, following = make()
            record = (state.task_dir(task) / "state.json").read_bytes()
            with self.subTest(make=make.__name__):
                for command in (("gate", "check"), ("worktree", "add")):
                    code, error = self.call(command, WORKS[command], task, step)
                    self.assertEqual(code, 2)
                    self.assertIn(f"Step {step} is {status}, so it has no work left", error)
                self.assertEqual(((state.task_dir(task) / "state.json").read_bytes(), self.outside()), (record, before))
                self.assertEqual(self.cli("step", "start", task, following)[0], 0)

    def test_a_task_that_an_earlier_version_blocked_at_the_gate_of_such_a_step_can_go_on(self):
        task = self.task(document="paper", text="feedback", language="en", use=["humanizer_academic"])
        state.mutate(task, lambda s: s.update(status="blocked", block_reason={"kind": "gate", "step": "polish"}))
        shown = state.summary(task)["cannot_run"]
        self.assertIn(f"run nstack reopen {task} --reason R", shown)
        self.assertNotIn("approve", shown)
        self.assertEqual(self.cli("reopen", task, "--reason", "the step is skipped")[0], 0)
        self.assertEqual(self.cli("step", "start", task, "rubric")[0], 0)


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
            # A figure plan designs and draws. The step that designs covers both, and the step that draws may not design.
            ("paper-draft", everything, "figure_design", "paper-figures", {"figures": "design"}, True),
            ("paper-draft", everything, "figure_drawing", "paper-figures", {"figures": "design"}, False),
            ("paper-draft", everything, "figure_drawing", "paper-draft", {"text": "edit"}, False),
            ("paper-figures", {"figures": "design"}, "design", "paper-figures", {"figures": "design"}, True),
            ("paper-figures", {"figures": "design"}, "draw", "paper-figures", {"figures": "design"}, False),
            ("paper-figures", {"figures": "design"}, "draw", "paper-figures", {"figures": "propose"}, True),
            ("paper-draft", everything, "polish", "paper-figures", {"figures": "design"}, False),
            ("paper-revision", {"manuscript": "revise"}, "revise", "paper-revision", {"manuscript": "revise"}, True),
            ("paper-revision", {"manuscript": "revise"}, "revise", "paper-revision", {"manuscript": "revise", "figures": "design"}, False),
            # The rounds cover one pass of polishing, and a polish covers no rounds. Neither covers a draft.
            ("paper-improve", {"text": "edit"}, "improve", "paper-improve", {"text": "edit"}, True),
            ("paper-improve", {"text": "edit"}, "improve", "prose-polish", {"text": "edit"}, True),
            ("paper-improve", {"text": "edit"}, "improve", "paper-draft", {"text": "edit"}, False),
            ("paper-improve", {"text": "edit"}, "record", "prose-polish", {"text": "edit"}, False),
            ("paper-improve", {}, "improve", "prose-polish", {"text": "edit"}, False),
            ("prose-polish", {"text": "edit"}, "polish", "paper-improve", {"text": "edit"}, False),
            ("paper-plan", {"text": "edit"}, "plan", "paper-plan", {"text": "edit"}, True),
            ("paper-plan", {"text": "edit"}, "plan", "prose-polish", {"text": "edit"}, False),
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

    def test_only_a_child_of_a_panel_step_sends_the_paper_and_only_the_paper_of_its_parent(self):
        for above, step, kind, allowed in (("paper-improve", "panel", "paper-review", True), ("paper-improve", "panel", "paper-improve", True), ("paper-review", "panel", "paper-review", True),
                                           ("paper-improve", "record", "paper-review", False), ("paper-improve", "improve", "paper-improve", False), ("paper-review", "review", "paper-review", False), ("paper-review", "packet", "paper-review", False)):
            for target, same in (("main.tex", True), ("the paper that I review", False)):
                with self.subTest(parent=above, step=step, child=kind, target=target):
                    parent = self.task(above, panel=["claude", "codex"], target="main.tex")
                    code, task, error = self.child(parent, step, kind, panel=["codex"], target=target)
                    self.assertEqual(code, 0 if allowed and same else 2, error)
                    if not same:
                        self.assertIn('or that sends the paper to other models, works on the target of its parent', error)
                    elif not allowed:
                        self.assertIn(f"Step panel of the child would send the paper to other models, and step {step} of its parent does not", error)
                    else:
                        # The yes of the user for the parent is not one for the child.
                        self.assertEqual(self.saved(task, "panel")["gates"], ["paid_api"])
                    state.close(parent, "next case")
        parent = self.task("paper-review", target="main.tex")
        code, _, error = self.child(parent, "review", "paper-review", panel=["claude"], target="main.tex")
        self.assertEqual(code, 2)
        self.assertIn("The child says panel = claude, and the reading of its parent says none", error)
        # An engineering task has no reading, so nobody asked for a panel there.
        for kind, step in (("feature", "implement"), ("review-only", "review")):
            code, _, error = self.child(self.engineering(kind), step, "paper-review", panel=["claude"])
            with self.subTest(parent=kind):
                self.assertEqual(code, 2)
                self.assertIn(f"Step panel of the child would send the paper to other models, and step {step} of its parent does not. Give \"panel\": [] in the reading of the child", error)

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
        step = self.saved(task, "polish")
        self.assertEqual(step["owner"], "wstack.paper-writing.polish")
        self.assertIn(f'The user set these limits: "Don’t touch Fig."; "No humanizer_academic.". Around them the user wrote: "{request.rstrip(".")}".', step["brief"])
        state.close(task, "next case")
        code, _, error = self.child(parent, "polish", document="paper", language="en", use=["humanizer_academic"])
        self.assertEqual(code, 1)
        self.assertIn("the parent task rules out humanizer_academic", error)
        nothing = self.task(request="Polish the note", refuse="all")
        self.assertEqual(self.child(nothing, "polish", language="en", use=["humanizer"])[0], 1)
        self.assertEqual(self.saved(self.child(nothing, "polish", language="en")[1], "polish")["owner"], "builtin.write")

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

    def test_a_task_that_replaces_a_child_works_for_the_same_step_with_the_same_authority(self):
        request = "Polish my abstract. Do not edit any files."
        parent = self.task(request=request, refuse="all", limits=["Do not edit any files."], ruled_out=["text"])
        child = self.child(parent, "polish", request="Polish line 1")[1]
        for changes, code, reason in (({"text": "edit"}, 2, "step polish of its parent does not allow this edit"), ({"language": "en", "use": ["humanizer"]}, 1, "the parent task rules out humanizer")):
            for options in ((), ("--no-save",)):
                with self.subTest(reading=changes, options=options):
                    result = self.replace(child, "Polish line 1", *options, **changes)
                    self.assertEqual((result[0], result[1]), (code, None))
                    self.assertIn(reason, result[2])
                    self.assertEqual(state.get(child)["status"], "active")
        code, second, error = self.replace(child, "Polish line 1", language="en")
        self.assertEqual((code, error), (0, ""))
        item = state.get(second)
        self.assertEqual((item["parent_task"], item["parent_step"], item["orchestrator_depth"], self.saved(second, "polish")["owner"]), (parent, "polish", 1, "builtin.write"))
        self.assertIn("Do not edit any files.", self.saved(second, "polish")["brief"])
        # The task that replaces the second one keeps them too, and it stops with the parent.
        third = self.replace(second, "Polish line 1")[1]
        self.assertEqual(state.get(third)["parent_task"], parent)
        state.close(parent, "later")
        self.assertEqual(self.cli("step", "start", third, "polish")[0], 1)
        self.assertEqual(self.replace(third, "Polish line 1")[0], 2)

    def test_a_task_that_replaces_a_child_can_name_another_parent_which_is_checked(self):
        first, second, closed = self.task(text="edit"), self.task(text="edit"), self.task(text="edit")
        state.close(closed, "done")
        proposal = self.task()
        child = self.child(first, "polish", request="Polish line 1", text="edit")[1]
        for parent in (closed, proposal):
            self.assertEqual(self.replace(child, "Polish line 1", "--child-of", parent, "--step", "polish", text="edit")[0], 2)
        for options in (("--step", "polish"), ("--child-of", second), ("--child-of", "", "--step", "polish"), ("--child-of", "", "--step", "")):
            with self.subTest(options=options):
                self.assertEqual(self.replace(child, "Polish line 1", *options, text="edit")[0], 1)
        self.assertEqual(state.get(child)["status"], "active")
        code, task, error = self.replace(child, "Polish line 1", "--child-of", second, "--step", "polish", text="edit")
        self.assertEqual((code, error, state.get(task)["parent_task"]), (0, "", second))

    def test_an_empty_parent_or_an_empty_task_to_replace_is_not_the_same_as_none(self):
        for options in (("--child-of", "", "--step", ""), ("--supersedes", "")):
            with self.subTest(options=options):
                self.assertEqual(WritingCase.cli(self, "plan", "Polish line 1", "--type", "prose-polish", "--reading", json.dumps(least("prose-polish")), *options)[0], 1)
        self.assertEqual(state.every(), {})

    def test_a_child_that_edits_works_on_the_target_of_its_parent(self):
        for above, step, kind, editing in (("prose-polish", "polish", "prose-polish", {"text": "edit"}), ("paper-figures", "design", "paper-figures", {"figures": "design"}), ("paper-revision", "revise", "paper-revision", {"manuscript": "revise"})):
            parent = self.task(above, target="abstract.tex", **editing)
            for target, allowed in (("appendix.tex", False), ("the first line of abstract.tex", False), ("abstract", False), ("abstract.tex", True)):
                with self.subTest(parent=above, target=target):
                    code, task, error = self.child(parent, step, kind, target=target, **editing)
                    self.assertEqual(code, 0 if allowed else 2, error)
                    if not allowed:
                        self.assertIn('Give "target": "abstract.tex"', error)
            # A child that changes no file may look elsewhere, and it cannot turn into one that does.
            state.close(task, "next case")
            request = f"Look at the appendix for the {above}"
            code, task, error = self.child(parent, step, kind, target="appendix.tex", request=request)
            self.assertEqual(code, 0, error)
            self.assertEqual(self.replace(task, request, kind=kind, target="appendix.tex", **editing)[0], 2)

    def test_two_targets_that_look_the_same_after_redaction_are_two_targets(self):
        parent = self.task(target="the letter to a@example.org", text="edit")
        self.assertNotIn("example.org", (state.task_dir(parent) / "state.json").read_text())
        self.assertEqual(self.child(parent, "polish", target="the letter to b@example.org", text="edit")[0], 2)
        self.assertEqual(self.child(parent, "polish", target="the letter to a@example.org", text="edit")[0], 0)

    def test_a_target_is_the_same_only_character_for_character(self):
        parent = self.task(target="a b.tex", text="edit")
        for other in ("a  b.tex", "a b.tex ", "a\tb.tex", "a\u00a0b.tex", "A b.tex"):
            with self.subTest(target=other):
                code, _, error = self.child(parent, "polish", target=other, text="edit")
                self.assertEqual(code, 2)
                self.assertIn('Give "target": "a b.tex", character for character', error)
        child = self.child(parent, "polish", request="Polish line 1", target="a b.tex", text="edit")[1]
        self.assertEqual(self.replace(child, "Polish line 1", target="a  b.tex", text="edit")[0], 2)
        # White space still does not tell two requests apart.
        self.assertEqual(state.request_id("/nstack Polish  a b.tex"), state.request_id("Polish a\nb.tex"))

    def test_a_child_of_an_engineering_task_names_its_own_target(self):
        parent = state.save(router.build_plan("Look at the paper pipeline", None, self.found, "claude", {"type": "feature", "state_root": self.state}), "Look at the paper pipeline")["task_id"]
        self.assertEqual(self.child(parent, "implement", target="README.md", text="edit")[0], 0)

    def test_a_child_is_planned_ahead_and_works_only_when_the_step_of_its_parent_can_start(self):
        parent = self.task("paper-draft", text="edit", polish="edit", refuse="all")
        child = self.child(parent, "polish", text="edit")[1]
        before = (state.task_dir(child) / "state.json").read_bytes()
        for done, waits_for in ((None, "draft, questions, claims, rubric"), ("rubric", "draft, questions, claims"), ("claims", "draft, questions")):
            if done:
                state.step_transition(parent, "start", done)
                state.step_transition(parent, "done", done, "test", unverified=True)
            for command, arguments in WORKS.items():
                if command != ("plan",):  # A child has no children in any state.
                    with self.subTest(done=done, command=command):
                        code, error = self.call(command, arguments, child)
                        self.assertEqual(code, 2)
                        self.assertIn(f"Step polish of the parent task {parent} requires completed steps: {waits_for}.", error)
            shown = state.summary(child)
            self.assertIsNone(shown["next_step"])
            self.assertIn(f"requires completed steps: {waits_for}.", shown["cannot_run"])
        self.assertEqual((state.task_dir(child) / "state.json").read_bytes(), before)
        state.step_transition(parent, "skip", "draft")
        self.assertIn("requires completed steps: questions.", state.summary(child)["cannot_run"])
        state.step_transition(parent, "skip", "questions")
        self.assertEqual(state.summary(child)["next_step"], "polish")
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 0)

    def test_a_child_works_for_a_step_that_runs_although_it_was_started_early(self):
        parent = self.task("paper-draft", text="edit", polish="edit", refuse="all")
        child = self.child(parent, "polish", text="edit")[1]
        state.step_transition(parent, "start", "polish", "the user has the draft", force=True)
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 0)

    def test_a_child_waits_for_the_approvals_of_the_step_of_its_parent(self):
        parent = self.task(text="edit", document="paper", language="en", use=["humanizer_academic"])
        self.assertEqual(self.saved(parent, "polish")["gates"], ["paid_api"])
        self.assertEqual(self.cli("step", "skip", parent, "rubric")[0], 0)
        child = self.child(parent, "polish", text="edit", refuse=["humanizer_academic"], document="paper", language="en")[1]
        code, error = self.cli("step", "start", child, "rubric")
        self.assertEqual(code, 3)
        self.assertIn(f"nstack approve {parent} paid_api --by user", error)
        self.assertEqual(self.cli("approve", parent, "paid_api", "--by", "user")[0], 0)
        self.assertEqual(self.cli("step", "start", child, "rubric")[0], 0)

    def test_a_child_and_its_parent_need_a_yes_each_and_a_new_one_after_a_failure(self):
        def say_yes(task):
            self.assertEqual(self.cli("approve", task, "paid_api", "--by", "user"), (0, ""))
            self.assertEqual(self.cli("gate", "check", task, "panel"), (0, ""))

        parent = self.task("paper-improve", panel=["claude"], target="main.tex")
        state.step_transition(parent, "skip", "rubric")
        child = self.child(parent, "panel", "paper-improve", panel=["claude"], target="main.tex")[1]
        say_yes(parent)
        state.step_transition(child, "skip", "rubric")
        self.assertEqual(self.cli("step", "start", child, "panel")[0], 3)
        say_yes(child)
        for action in ("start", "fail"):
            self.assertEqual(self.cli("step", action, child, "panel"), (0, ""))
        # The child needs another yes, and the one for the attempt of the parent stands.
        self.assertEqual((self.cli("step", "start", child, "panel")[0], list(state.get(parent)["approvals"])), (3, ["paid_api"]))
        say_yes(child)
        for action in ("start", "fail"):
            self.assertEqual(self.cli("step", action, parent, "panel"), (0, ""))
        code, error = self.cli("step", "start", child, "panel")
        self.assertEqual(code, 3)
        self.assertIn(f"nstack approve {parent} paid_api --by user. A yes is for one attempt, so one for an earlier attempt does not count", error)
        say_yes(parent)
        self.assertEqual(self.cli("step", "start", parent, "panel"), (0, ""))
        code, error = self.cli("step", "start", child, "panel")
        self.assertEqual(code, 3)
        self.assertIn(f"nstack approve {child} paid_api --by user", error)
        say_yes(child)
        self.assertEqual(self.cli("step", "start", child, "panel"), (0, ""))

    def test_an_attempt_that_runs_can_be_ended_after_its_task_lost_the_right_to_work(self):
        def parent_step(parent, child): state.step_transition(parent, "skip", "polish")
        def parent_closed(parent, child): state.close(parent, "later")
        def parent_replaced(parent, child): self.task(old=parent)
        def closed(parent, child): state.close(child, "later")
        for lose in (parent_step, parent_closed, parent_replaced, closed):
            for end in (("step", "fail", "CHILD", "polish", "--note", "stopped"), ("close", "CHILD", "--reason", "stopped")):
                parent = self.task(text="edit")
                child = self.child(parent, "polish", text="edit")[1]
                # The second failure of a step blocks an active task, and it must not wake a closed one.
                for action in ("start", "fail", "start"):
                    state.step_transition(child, action, "polish")
                lose(parent, child)
                status = state.get(child)["status"]
                with self.subTest(lose=lose.__name__, end=end[0]):
                    for action in ("done", "skip", "start"):
                        self.assertNotEqual(self.cli("step", action, child, "polish")[0], 0)
                    self.assertEqual(self.cli(*(child if x == "CHILD" else x for x in end)), (0, ""))
                    item = state.get(child)
                    if end[0] == "step":
                        self.assertEqual((item["step_status"]["polish"], item["known_failures"][-1]["note"]), ("failed", "stopped"))
                        self.assertEqual(item["status"], "blocked" if status == "active" else "closed")
                        self.assertNotEqual(self.cli("step", "fail", child, "polish", "--note", "again")[0], 0)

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


START_PARENT_POLISH, FAIL_PARENT_POLISH, CLOSE_PARENT, REOPEN_PARENT = ("step", "start", TASK, "polish"), ("step", "fail", TASK, "polish"), ("close", TASK, "--reason", "later"), ("reopen", TASK, "--reason", "go on")


class EngineeringStep(NamedTuple):
    task_type: str
    step: str
    child_may: str
    paid_step_exits: int


class FamilyYesTests(RuleCase):
    """The user's yes to a step that hands a text to another model, when the parent or a child of the task may change the text."""

    PAID = {"language": "en", "use": ["humanizer_academic"]}
    ENGINEERING = (EngineeringStep(task_type="feature", step="implement", child_may="edit", paid_step_exits=3), EngineeringStep(task_type="review-only", step="review", child_may="propose", paid_step_exits=0))

    def yes(self, task):
        return self.cli("approve", task, "paid_api", "--by", "user", "--note", "the text as it stands")

    def holds(self, task):
        return "paid_api" in state.get(task)["approvals"]

    def files(self, task):
        return {path.name: path.read_bytes() for path in state.task_dir(task).iterdir() if path.is_file()}

    def over(self, task, *steps):
        for step in steps:
            self.assertEqual(self.cli("step", "skip", task, step), (0, ""))

    def drafting(self):
        """A parent with a yes for its polish, and a child that can start to edit for the draft step before it."""
        parent = self.task("paper-draft", text="edit", polish="edit", **self.PAID)
        self.over(parent, "rubric", "claims")
        self.assertEqual(self.yes(parent), (0, ""))
        child = self.child(parent, "draft", "paper-draft", text="edit", language="en")[1]
        self.over(child, "rubric", "claims")
        return parent, child

    def polishing(self):
        """A parent whose polish has its yes, and a child that polishes for this step with another skill."""
        parent = self.task(text="edit", document="paper", **self.PAID)
        self.over(parent, "rubric")
        self.assertEqual(self.yes(parent), (0, ""))
        child = self.child(parent, "polish", text="edit", document="paper", language="en")[1]
        self.over(child, "rubric")
        return parent, child

    def paid_child(self, parent, step, text="edit"):
        child = self.child(parent, step, text=text, document="paper", **self.PAID)[1]
        self.over(child, "rubric")
        return child

    def parent_and_child_for_its_paid_step_with_a_yes_each(self):
        parent = self.task(text="edit", document="paper", **self.PAID)
        self.over(parent, "rubric")
        self.assertEqual(self.yes(parent), (0, ""))
        child = self.paid_child(parent, "polish")
        self.assertEqual(self.yes(child), (0, ""))
        return parent, child

    def parent_and_child_for_its_draft_with_a_yes_to_the_child(self):
        parent = self.task("paper-draft", text="edit", polish="edit", figures="design", **self.PAID)
        self.over(parent, "rubric", "claims")
        child = self.child(parent, "draft", "paper-draft", text="edit", polish="propose", **self.PAID)[1]
        self.over(child, "rubric", "claims", "draft", "questions")
        self.assertEqual(self.yes(child), (0, ""))
        return parent, child

    def disk_full_for(self, task):
        write = state._write

        def fail(directory, value):
            if value["task_id"] == task:
                raise OSError("disk full")
            write(directory, value)

        return patch.object(state, "_write", fail)

    def check_the_child_is_asked_again_after(self, *commands, family=None, by_step="polish"):
        parent, child = family or self.parent_and_child_for_its_paid_step_with_a_yes_each()
        for command in commands:
            self.assertEqual(self.yes(parent) if command == "yes" else self.cli(*(parent if x == TASK else x for x in command)), (0, ""))
        code, error = self.cli("step", "start", child, "polish")
        self.assertEqual(code, 3)
        self.assertIn(f"nstack approve {child} paid_api --by user", error)
        self.assertFalse(self.holds(child))
        ended = [event["data"] for event in state.events(child) if event["type"] == "approval_ended"]
        self.assertEqual([(data["by_task"], data["by_step"], data["ended_approvals"]["paid_api"]["note"]) for data in ended], [(parent, by_step, "the text as it stands")])
        self.assertEqual([self.yes(child), self.cli("step", "start", child, "polish")], [(0, "")] * 2)

    def test_a_child_that_starts_to_edit_ends_the_yes_of_its_parent(self):
        parent = self.task("paper-draft", text="edit", polish="edit", **self.PAID)
        self.over(parent, "rubric", "claims")
        self.assertEqual(self.yes(parent), (0, ""))
        child = self.child(parent, "draft", "paper-draft", text="edit", language="en")[1]
        for step in ("rubric", "claims"):
            # A step that only reads leaves the text as the user knew it.
            self.assertEqual(self.cli("step", "start", child, step), (0, ""))
            self.assertEqual(self.cli("step", "done", child, step, "--unverified", "--note", "test"), (0, ""))
        self.assertTrue(self.holds(parent))
        self.assertEqual(self.cli("step", "start", child, "draft"), (0, ""))
        event = state.events(parent)[-1]
        self.assertEqual((event["type"], event["data"]["by_task"], event["data"]["by_step"]), ("approval_ended", child, "draft"))
        self.assertEqual({key: event["data"]["ended_approvals"]["paid_api"][key] for key in ("by", "note")}, {"by": "user", "note": "the text as it stands"})
        self.assertEqual(self.child(child, "draft", "paper-draft", text="edit", language="en")[0], 2)  # There is no child of a child.
        self.assertEqual(self.cli("step", "done", child, "draft", "--no-changes", "--note", "test"), (0, ""))
        self.assertEqual(self.cli("close", child, "--reason", "done"), (0, ""))
        self.over(parent, "draft", "questions")
        for command in (("step", "start", parent, "polish"), ("step", "start", parent, "polish", "--force", "--note", "x"), ("gate", "check", parent, "polish")):
            with self.subTest(command=command):
                self.assertEqual(self.cli(*command)[0], 3)
        self.assertEqual([self.yes(parent), self.cli("gate", "check", parent, "polish"), self.cli("step", "start", parent, "polish")], [(0, "")] * 3)

    def test_a_parent_or_another_child_that_starts_to_edit_ends_the_yes_of_a_child(self):
        parent, child = self.parent_and_child_for_its_draft_with_a_yes_to_the_child()
        polish = ("step", "start", child, "polish")
        self.assertEqual(self.cli("step", "start", parent, "draft"), (0, ""))
        self.assertEqual((self.cli(*polish)[0], state.events(child)[-1]["data"]["by_task"]), (3, parent))
        # The parent runs its step, and the child works for it.
        self.assertEqual(self.yes(child), (0, ""))
        self.assertEqual(self.cli("step", "start", parent, "figure_design", "--force", "--note", "x"), (0, ""))
        other = self.child(parent, "figure_design", "paper-figures", figures="design")[1]
        self.over(other, "rubric")
        self.assertEqual(self.yes(child), (0, ""))
        self.assertEqual(self.cli("step", "start", other, "design"), (0, ""))
        self.assertEqual((self.cli(*polish)[0], state.events(child)[-1]["data"]["by_task"]), (3, other))
        self.assertEqual([self.yes(child), self.cli(*polish)], [(0, "")] * 2)

    def test_an_engineering_parent_that_starts_to_edit_ends_the_yes_of_a_child_and_keeps_its_own_approval(self):
        for kind, step, text, code in self.ENGINEERING:
            with self.subTest(step=step):
                parent = self.engineering(kind)
                self.assertEqual(self.yes(parent), (0, ""))
                child = self.paid_child(parent, step, text)
                self.assertEqual(self.yes(child), (0, ""))
                self.assertEqual(self.cli("step", "start", parent, step), (0, ""))
                self.assertEqual(self.cli("step", "start", child, "polish")[0], code)
                if code:
                    self.assertEqual(state.events(child)[-1]["data"].get("by_task"), parent)
                    self.assertEqual([self.yes(child), self.cli("step", "start", child, "polish")], [(0, "")] * 2)
                self.assertTrue(self.holds(parent))
                self.assertEqual(self.yes(parent), (0, ""))
                self.assertEqual([self.cli("close", parent, "--reason", "later"), self.cli("reopen", parent, "--reason", "go on")], [(0, "")] * 2)
                self.assertFalse(self.holds(parent))

    def test_an_engineering_child_that_starts_to_edit_ends_the_yes_of_a_writing_child_next_to_it(self):
        parent = self.engineering("feature")
        for step in ("implement", "verify"):
            self.assertEqual(self.cli("step", "start", parent, step, "--force", "--note", "x"), (0, ""))
        child, other = self.paid_child(parent, "implement"), self.child(parent, "verify", "bug-fix")[1]
        self.assertEqual(self.yes(child), (0, ""))
        self.assertEqual(self.cli("step", "start", other, "fix"), (0, ""))
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 3)
        self.assertEqual(state.events(child)[-1]["data"].get("by_task"), other)

    def test_the_yes_of_a_child_ends_when_its_engineering_parent_is_reopened(self):
        for (kind, step, text, code), runs in itertools.product(self.ENGINEERING, (False, True)):
            with self.subTest(step=step, runs=runs):
                parent = self.engineering(kind)
                if runs:
                    self.assertEqual(self.cli("step", "start", parent, step), (0, ""))
                child = self.paid_child(parent, step, text)
                self.assertEqual(self.yes(child), (0, ""))
                self.check_the_child_is_asked_again_after(CLOSE_PARENT, REOPEN_PARENT, family=(parent, child), by_step=step if runs and code else None)

    def test_the_yes_of_a_child_for_a_step_without_a_gate_ends_when_its_writing_parent_is_reopened(self):
        self.check_the_child_is_asked_again_after(CLOSE_PARENT, REOPEN_PARENT, family=self.parent_and_child_for_its_draft_with_a_yes_to_the_child(), by_step=None)

    def test_a_step_whose_owner_the_registry_does_not_know_counts_as_one_that_may_change_files(self):
        parent = self.engineering("feature", implement="nobody.known")
        self.assertEqual(self.child(parent, "implement", text="edit", document="paper", **self.PAID)[0], 2)
        child = self.paid_child(parent, "implement", "propose")
        self.assertEqual(self.yes(child), (0, ""))
        self.assertEqual(self.cli("step", "start", parent, "implement"), (0, ""))
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 3)

    def test_a_step_that_the_plan_skips_has_its_gate_all_the_same(self):
        task = self.task("paper-improve", text="edit")
        self.over(task, "rubric", "questions", "record")
        self.assertEqual((self.saved(task, "panel")["status"], self.saved(task, "panel")["gates"]), ("skipped", []))
        self.assertEqual([self.yes(task), self.cli("step", "start", task, "improve")], [(0, "")] * 2)
        self.assertFalse(self.holds(task))
        self.assertEqual(self.yes(task)[0], 3)

    def test_the_yes_of_a_child_ends_when_the_attempt_of_its_parent_fails(self):
        self.check_the_child_is_asked_again_after(START_PARENT_POLISH, FAIL_PARENT_POLISH, "yes", START_PARENT_POLISH)

    def test_the_yes_of_a_child_ends_when_its_parent_is_reopened_in_the_middle_of_the_attempt(self):
        self.check_the_child_is_asked_again_after(START_PARENT_POLISH, CLOSE_PARENT, REOPEN_PARENT, "yes")

    def test_the_yes_of_a_child_ends_when_its_parent_is_reopened_before_the_attempt(self):
        self.check_the_child_is_asked_again_after(CLOSE_PARENT, REOPEN_PARENT, "yes", START_PARENT_POLISH, by_step=None)

    def test_the_yes_of_a_child_ends_when_its_parent_failed_twice_and_is_reopened(self):
        self.check_the_child_is_asked_again_after(START_PARENT_POLISH, FAIL_PARENT_POLISH, "yes", START_PARENT_POLISH, FAIL_PARENT_POLISH, REOPEN_PARENT, "yes", START_PARENT_POLISH)

    def test_the_yes_of_a_child_ends_when_its_engineering_parent_failed_twice_and_is_reopened(self):
        parent = self.engineering("feature")
        child = self.paid_child(parent, "implement")
        start, fail = ("step", "start", TASK, "implement"), ("step", "fail", TASK, "implement")
        for command in (start, fail, start):
            self.assertEqual(self.call((), command, parent), (0, ""))
        self.assertEqual(self.yes(child), (0, ""))
        self.check_the_child_is_asked_again_after(fail, REOPEN_PARENT, family=(parent, child), by_step=None)

    def test_an_approval_that_no_step_of_a_child_waits_for_outlives_the_attempt_and_the_reopening_of_its_parent(self):
        parent, child = self.polishing()
        self.assertEqual(self.yes(child), (0, ""))
        for command in (START_PARENT_POLISH, FAIL_PARENT_POLISH, CLOSE_PARENT, REOPEN_PARENT):
            self.assertEqual(self.call((), command, parent), (0, ""))
            self.assertTrue(self.holds(child))
        self.assertFalse(self.holds(parent))

    @unittest.expectedFailure
    def test_no_attempt_of_a_parent_ends_and_no_parent_is_reopened_while_the_folder_of_its_child_cannot_be_searched(self):
        for lead_up, command, way_back in (((START_PARENT_POLISH,), FAIL_PARENT_POLISH, ("yes", START_PARENT_POLISH)), ((START_PARENT_POLISH, CLOSE_PARENT), REOPEN_PARENT, ("yes",))):
            parent, child = self.parent_and_child_for_its_paid_step_with_a_yes_each()
            for earlier in lead_up:
                self.assertEqual(self.call((), earlier, parent), (0, ""))
            before = self.files(parent)
            with self.subTest(command=command[:2]):
                with self.unsearchable(state.task_dir(child)):
                    code, error = self.call((), command, parent)
                self.assertEqual(code, 1)
                self.assertIn(f"Permission denied: '{state.task_dir(child) / 'state.json'}'", error)
                self.assertEqual(self.files(parent), before)
                self.check_the_child_is_asked_again_after(command, *way_back, family=(parent, child))

    def test_a_crash_while_the_attempt_of_a_parent_ends_leaves_no_yes_of_the_child_without_the_one_of_the_parent(self):
        for broken, child_holds in (("child", True), ("parent", False)):
            parent, child = self.parent_and_child_for_its_paid_step_with_a_yes_each()
            self.assertEqual(self.cli("step", "start", parent, "polish"), (0, ""))
            with self.subTest(broken=broken):
                with self.disk_full_for({"child": child, "parent": parent}[broken]):
                    self.assertEqual(self.cli("step", "fail", parent, "polish")[0], 1)
                self.assertEqual((state.get(parent)["step_status"]["polish"], self.holds(parent), self.holds(child)), ("running", True, child_holds))
                self.assertEqual(self.cli("step", "fail", parent, "polish"), (0, ""))
                self.assertEqual((self.holds(parent), self.holds(child)), (False, False))

    def test_a_crash_while_a_parent_is_reopened_leaves_no_child_that_works_on_a_yes_from_before(self):
        for broken, child_holds in (("child", True), ("parent", False)):
            parent, child = self.parent_and_child_for_its_draft_with_a_yes_to_the_child()
            self.assertEqual(self.cli("close", parent, "--reason", "later"), (0, ""))
            with self.subTest(broken=broken):
                with self.disk_full_for({"child": child, "parent": parent}[broken]):
                    self.assertEqual(self.cli("reopen", parent, "--reason", "go on")[0], 1)
                self.assertEqual((state.get(parent)["status"], self.holds(child)), ("closed", child_holds))
                self.assertEqual(self.cli("reopen", parent, "--reason", "go on"), (0, ""))
                self.assertFalse(self.holds(child))

    def test_a_crash_while_a_step_of_another_child_starts_leaves_no_yes_of_a_child_without_the_one_of_the_parent(self):
        parent, other = self.drafting()
        self.assertEqual(self.cli("step", "start", parent, "polish", "--force", "--note", "x"), (0, ""))
        child = self.paid_child(parent, "polish")
        self.assertEqual(self.yes(child), (0, ""))
        with self.disk_full_for(child):
            self.assertEqual(self.cli("step", "start", other, "draft")[0], 1)
        self.assertEqual((self.holds(parent), self.holds(child)), (True, True))
        self.assertEqual(self.cli("step", "start", other, "draft"), (0, ""))
        self.assertEqual((self.holds(parent), self.holds(child)), (False, False))

    def test_a_parent_and_its_child_keep_a_yes_each_in_one_attempt(self):
        parent, child = self.parent_and_child_for_its_paid_step_with_a_yes_each()
        for task in (parent, child):
            self.assertEqual(self.cli("step", "start", task, "polish"), (0, ""))
        for task in (child, parent):
            self.assertEqual(self.cli("step", "done", task, "polish", "--no-changes", "--note", "test"), (0, ""))
        # Under a step that needs no yes, nothing covers what the parent changes.
        parent = self.task("paper-improve", text="edit", use=["humanizer_academic"])
        self.over(parent, "rubric", "questions", "record")
        child = self.child(parent, "improve", text="edit", document="paper", **self.PAID)[1]
        self.over(child, "rubric")
        self.assertEqual(self.yes(child), (0, ""))
        self.assertEqual(self.cli("step", "start", parent, "improve"), (0, ""))
        self.assertEqual(self.cli("step", "start", child, "polish")[0], 3)

    def test_a_start_that_is_refused_leaves_the_parent_as_it_was(self):
        parent = self.task("paper-draft", text="edit", polish="edit", **self.PAID)
        self.over(parent, "rubric", "claims")
        self.assertEqual(self.yes(parent), (0, ""))
        child = self.child(parent, "draft", "paper-draft", text="edit", language="en")[1]
        before = self.files(parent)
        for label, prepare, code in (("too early", lambda: None, 2), ("not allowed by its reading", lambda: self.over(child, "rubric", "claims") or state.mutate(child, lambda s: s["reading"].update(text="propose")), 2), ("closed", lambda: state.close(child, "x"), 1)):
            prepare()
            with self.subTest(case=label):
                self.assertEqual(self.cli("step", "start", child, "draft")[0], code)
                self.assertEqual(self.files(parent), before)

    def test_after_a_crash_between_the_two_writes_the_user_is_asked_again(self):
        for broken, holds in (("child", False), ("parent", True)):
            parent, child = self.drafting()
            with self.subTest(broken=broken):
                with self.disk_full_for({"child": child, "parent": parent}[broken]):
                    self.assertEqual(self.cli("step", "start", child, "draft")[0], 1)
                self.assertEqual((state.get(child)["step_status"]["draft"], self.holds(parent)), ("pending", holds))
                self.assertEqual(self.cli("step", "start", child, "draft"), (0, ""))
                self.assertFalse(self.holds(parent))
                self.assertEqual(sum("ended_approvals" in event["data"] for event in state.events(parent)), 1)

    def test_a_child_changes_files_for_a_step_with_a_yes_only_within_its_attempt(self):
        parent, child = self.polishing()
        before = self.files(parent)
        for options in ((), ("--force", "--note", "x")):
            code, error = self.cli("step", "start", child, "polish", *options)
            self.assertEqual(code, 2)
            self.assertIn(f"Run nstack step start {parent} polish first", error)
        self.assertEqual(self.files(parent), before)
        self.assertEqual(self.cli("step", "start", parent, "polish"), (0, ""))
        # One yes covers the attempt, with what the child changes in it.
        self.assertEqual(self.cli("step", "start", child, "polish"), (0, ""))
        self.assertTrue(self.holds(parent))
        self.assertEqual(self.cli("step", "done", child, "polish", "--no-changes", "--note", "test"), (0, ""))
        self.assertEqual(self.cli("step", "done", parent, "polish", "--no-changes", "--note", "test"), (0, ""))

    def test_a_child_that_still_edits_after_the_attempt_failed_holds_the_next_yes_up(self):
        parent, child = self.polishing()
        for task in (parent, child):
            self.assertEqual(self.cli("step", "start", task, "polish"), (0, ""))
        self.assertEqual(self.cli("step", "fail", parent, "polish"), (0, ""))
        code, error = self.yes(parent)
        self.assertEqual(code, 3)
        self.assertIn(f"end it with nstack step fail {child} polish", error)
        self.assertEqual(self.cli("step", "fail", child, "polish"), (0, ""))
        self.assertEqual([self.yes(parent), self.cli("step", "start", parent, "polish"), self.cli("step", "start", child, "polish")], [(0, "")] * 3)

    def test_an_attempt_that_goes_on_after_the_task_was_reopened_takes_a_new_yes_while_it_runs(self):
        parent, child = self.polishing()
        for task in (parent, child):
            self.assertEqual(self.cli("step", "start", task, "polish"), (0, ""))
        self.assertEqual(self.cli("close", parent, "--reason", "later"), (0, ""))
        self.assertEqual(self.cli("reopen", parent, "--reason", "go on"), (0, ""))
        self.assertEqual(self.cli("step", "done", child, "polish", "--no-changes", "--note", "test")[0], 3)
        # The gate names no step that the host would have to end before it asks the user.
        self.assertEqual([self.cli("gate", "check", parent, "polish"), self.yes(parent), self.cli("gate", "check", parent, "polish")], [(3, ""), (0, ""), (0, "")])
        for task in (child, parent):
            self.assertEqual(self.cli("step", "done", task, "polish", "--no-changes", "--note", "test"), (0, ""))

    def test_no_yes_is_recorded_while_a_step_may_change_the_text(self):
        def alone():
            task = self.task("paper-draft", text="edit", polish="edit", **self.PAID)
            self.over(task, "rubric", "claims")
            return task, task

        for make, end in itertools.product((alone, self.drafting), (("done", "--no-changes", "--note", "test"), ("fail", "--note", "test"))):
            parent, editor = make()
            self.assertEqual(self.cli("step", "start", editor, "draft"), (0, ""))
            with self.subTest(child=parent != editor, end=end[0]):
                for command in (("approve", parent, "paid_api", "--by", "user"), ("gate", "check", parent, "polish")):
                    code, error = self.cli(*command)
                    self.assertEqual(code, 3)
                    self.assertIn(f"Step draft of task {editor} runs and may change files, and a yes is for the text as it stands. Ask the user when that step is over", error)
                # The task does not wait at the gate, or the step could not end.
                self.assertEqual((state.get(parent)["status"], self.holds(parent)), ("active", False))
                self.assertEqual(self.cli("approve", parent, "push", "--by", "user"), (0, ""))
                self.assertEqual(self.cli("step", end[0], editor, "draft", *end[1:]), (0, ""))
                self.assertEqual(self.yes(parent), (0, ""))

    def test_a_child_that_edits_for_another_step_ends_the_yes_of_an_attempt_that_runs(self):
        parent, child = self.drafting()
        self.assertEqual(self.cli("step", "start", parent, "polish", "--force", "--note", "x"), (0, ""))
        self.assertEqual(self.cli("step", "start", child, "draft"), (0, ""))
        done = ("step", "done", parent, "polish", "--no-changes", "--note", "test")
        self.assertEqual(self.cli(*done)[0], 3)
        self.assertEqual(self.cli("step", "done", child, "draft", "--no-changes", "--note", "test"), (0, ""))
        self.assertEqual([self.yes(parent), self.cli(*done)], [(0, "")] * 2)

    def test_a_child_that_is_reopened_in_the_middle_of_an_edit_ends_a_yes_from_before(self):
        for edits in (False, True):
            parent, child = self.drafting()
            if edits:
                self.assertEqual(self.cli("step", "start", child, "draft"), (0, ""))
            self.assertEqual(self.cli("close", child, "--reason", "later"), (0, ""))
            self.assertEqual(self.yes(parent), (0, ""))
            for command, holds in ((("resume", child), True), (("reopen", child, "--reason", "go on"), not edits), (("resume", child), not edits)):
                with self.subTest(edits=edits, command=command[0]):
                    self.assertEqual(self.cli(*command), (0, ""))
                    self.assertEqual(self.holds(parent), holds)


if __name__ == "__main__":
    unittest.main()
