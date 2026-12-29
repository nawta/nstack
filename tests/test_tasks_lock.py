"""The one way to work under the lock of the tasks: what a command reads first, how long it waits, and that its effect is over before anybody else goes on."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from unittest.mock import patch

from nstack import parallel, research, state
from nstack.adapters import gbrain
from tests.test_task_rule import FOLDER, OPEN, STEP, TASK, WORKS, RuleCase
from tests.writing_fixtures import ROOT, WritingCase, least

# The commands that take the lock of the tasks, besides those that work for a task. Every other command goes on while somebody holds it.
CHANGES = {("close",): OPEN["close",], ("reopen",): (TASK, "--reason", "x"), ("budget", "check"): OPEN["budget", "check"], ("worktree", "remove"): (TASK, STEP)}
LOCKED = {**WORKS, **CHANGES}


def writes_state(*args):
    return True


def runs(*words):
    return lambda *args, **options: args[:len(words)] == words


# Where the effect of a command happens, when it is not a write to the state of a task. `parallel waves` has no effect.
EFFECTS = {
    ("worktree", "add"): (parallel, "git", runs("worktree", "add")),
    ("worktree", "remove"): (parallel, "git", runs("worktree", "remove")),
    ("lock", "acquire"): (parallel, "_set_holder", writes_state),
    ("research", "init"): (Path, "write_text", writes_state),
    ("research", "freeze"): (Path, "write_text", writes_state),
    ("research", "repro"): (Path, "write_text", writes_state),
    ("research", "trial"): (research, "_append_locked", writes_state),
    ("research", "confirm"): (research, "_append_locked", writes_state),
    ("memory", "commit"): (gbrain, "call", runs("put_page")),
}


class LockCase(RuleCase):
    def setUp(self):
        super().setUp()
        self.repository()

    def waiting(self, start):
        """Start a command in a thread and return its future once it waits for the lock of the tasks, which the caller holds."""
        flock, waits = state.flock, threading.Event()

        def tell(path, *rest):
            if path.name == "tasks.lock":
                waits.set()
            return flock(path, *rest)

        with patch.object(state, "flock", tell):
            answer = self.pool.submit(start)
            self.assertTrue(waits.wait(10), "the command does not wait for the lock")
        return answer

    @property
    def pool(self):
        if not hasattr(self, "_pool"):
            self._pool = ThreadPoolExecutor(4)
            self.addCleanup(self._pool.shutdown)
        return self._pool


class WaitingTests(LockCase):
    def test_no_command_waits_for_the_lock_without_an_end(self):
        for command, arguments in LOCKED.items():
            task = self.ready(command)
            with self.subTest(command=command), patch.object(state, "WAIT", 0.05), state.tasks_lock():
                begin = time.monotonic()
                code, error = self.call(command, arguments, task)
                self.assertLess(time.monotonic() - begin, 10)
                self.assertEqual(code, 1)
                self.assertIn(f"Another NStack command holds {self.state / 'tasks.lock'}", error)
            state.close(task, "next case")
        with patch.object(state, "WAIT", 0.05), state.tasks_lock():
            for command, arguments in OPEN.items():
                if command not in LOCKED:
                    with self.subTest(command=command):
                        self.assertEqual(self.call(command, arguments, task)[0], 0)

    def test_a_lease_with_a_timeout_waits_no_longer_for_any_lock(self):
        task = self.task(text="edit")
        with patch.object(state, "WAIT", 60), state.tasks_lock():
            begin = time.monotonic()
            code, error = self.cli("lock", "acquire", "free", "--task", task, "--timeout", "0.1")
            self.assertLess(time.monotonic() - begin, 10)
        self.assertEqual(code, 1)
        self.assertIn("Another NStack command holds", error)
        self.assertFalse(parallel.lock_status()["free"]["active"])
        # Without one, the command does not wait for a lease, and it waits for the lock like every other command.
        with state.tasks_lock():
            answer = self.waiting(lambda: self.cli("lock", "acquire", "free", "--task", task))
            self.assertFalse(answer.done())
        self.assertEqual(answer.result(10)[0], 0)
        self.assertEqual(self.cli("lock", "acquire", "free", "--task", task)[0], 1)

    def test_a_lease_is_never_the_lock_of_the_tasks(self):
        locks = self.home / ".nstack/locks"
        task = self.task(text="edit")
        with patch.dict(os.environ, NSTACK_STATE_ROOT=str(locks)):
            for name in ("tasks", "TASKS"):
                for command in (("acquire", name), ("acquire", name, "--task", task, "--timeout", "0.1"), ("release", name)):
                    with self.subTest(command=command):
                        code, error = self.cli("lock", *command)
                        self.assertEqual(code, 1)
                        self.assertIn("is the lock of the tasks", error)
            self.assertEqual(self.cli("lock", "acquire", "gpu:0")[0], 0)
        self.assertEqual(self.cli("lock", "acquire", "tasks")[0], 0)


class InsideTests(LockCase):
    """An NStack command in a program that another command runs under the lock."""

    def hook(self, script):
        path = self.root / ".git/hooks/post-checkout"
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)

    def nstack(self, *args):
        return " ".join(f"'{x}'" for x in (sys.executable, ROOT / "bin/nstack", *args))

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout

    def agree(self, task, paths):
        """What NStack and Git say about the worktrees of a task, which has to be the same."""
        self.assertEqual(list(json.loads(WritingCase.cli(self, "worktree", "list", task, "--json")[1]).values()), paths)
        self.assertEqual([line.split()[0] for line in self.git("worktree", "list").splitlines()], [str(self.root), *paths])
        self.assertEqual(len(self.git("branch", "--list", "nstack/*").splitlines()), len(paths))
        folder = self.state / "worktrees"
        self.assertEqual(sorted(map(str, folder.iterdir())) if folder.exists() else [], paths)

    def test_every_command_fails_at_once_when_the_command_above_it_holds_the_lock(self):
        for command, arguments in LOCKED.items():
            task = self.ready(command)
            with self.subTest(command=command), state.tasks_lock(), patch.object(state, "HELD_ABOVE", (str(self.state / "tasks.lock"),)), patch.object(state, "WAIT", 20):
                begin = time.monotonic()
                code, error = self.call(command, arguments, task)
                self.assertLess(time.monotonic() - begin, 10)
                self.assertEqual(code, 1)
                self.assertIn("The NStack command that started this program holds", error)
            state.close(task, "next case")
        # The mark of another state root, or of a command that is over, stops nothing.
        for held in ((str(self.root / "other/tasks.lock"),), (str(self.state / "tasks.lock"),)):
            with self.subTest(held=held), patch.object(state, "HELD_ABOVE", held):
                self.assertEqual(self.cli("step", "start", self.task(text="edit"), "polish"), (0, ""))

    def test_a_git_hook_that_calls_nstack_neither_waits_nor_leaves_a_checkout(self):
        task, other = self.task(text="edit"), self.task(text="edit")
        self.hook(self.nstack("lock", "acquire", "afterCheckout", "--task", other, "--timeout", "20"))
        code, error = self.cli("worktree", "add", task, "polish")
        self.assertEqual(code, 1)
        self.assertIn("The NStack command that started this program holds", error)
        self.agree(task, [])
        self.assertFalse(parallel.lock_status()["afterCheckout"]["active"])
        self.assertEqual(self.cli("step", "start", other, "polish"), (0, ""))
        # A hook that gets over the refusal keeps its checkout, and a command that needs no lock works in a hook.
        self.hook(f"{self.nstack('step', 'start', task, 'polish')} && exit 9\n{self.nstack('resume', task)}")
        self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))
        self.agree(task, [str(self.state / f"worktrees/{task}-polish")])
        self.assertEqual(state.get(task)["step_status"]["polish"], "pending")

    def test_a_checkout_that_failed_or_took_too_long_is_removed_with_its_branch(self):
        started, late = self.root / "started", self.root / "late"
        cases = (("a hook that fails", "echo no >&2; exit 3", 60, "no"), ("a hook that hangs", f"touch {started}; sleep 3; touch {late}", 1, "did not finish within 1 seconds"))
        for label, script, seconds, reason in cases:
            task = self.task(text="edit")
            self.hook(script)
            with self.subTest(case=label), patch.object(parallel, "GIT_SECONDS", seconds):
                code, error = self.cli("worktree", "add", task, "polish")
                self.assertEqual(code, 1)
                self.assertIn(reason, error)
                self.agree(task, [])
        self.hook("exit 0")
        with self.subTest(case="a base that does not exist"):
            self.assertEqual(self.cli("worktree", "add", task, "polish", "--base", "nothing")[0], 1)
            self.agree(task, [])
        with self.subTest(case="a record that cannot be written"), patch.object(state, "_write", side_effect=OSError("disk full")):
            self.assertEqual(self.cli("worktree", "add", task, "polish")[0], 1)
            self.agree(task, [])
        with self.subTest(case="an event that cannot be appended"), patch.object(state, "_event", side_effect=OSError("disk full")):
            self.assertEqual(self.cli("worktree", "add", task, "polish")[0], 1)
            self.agree(task, [])
        with self.subTest(case="the user stops it"), patch.object(state, "_write", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.cli("worktree", "add", task, "polish")
        self.agree(task, [])
        self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))
        # The hook that hung ended with Git.
        self.assertTrue(started.exists())
        time.sleep(max(0, started.stat().st_mtime + 3.5 - time.time()))
        self.assertFalse(late.exists())

    def test_a_worktree_that_was_removed_without_a_record_of_it_can_be_removed_again(self):
        for name in ("_write", "_event"):
            task = self.task(text="edit")
            self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))
            with self.subTest(fails=name), patch.object(state, name, side_effect=OSError("disk full")):
                self.assertEqual(self.cli("worktree", "remove", task, "polish")[0], 1)
            with self.subTest(fails=name):
                self.assertEqual(self.cli("worktree", "remove", task, "polish"), (0, ""))
                self.assertEqual(parallel.worktree_list(task), {})
                self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_a_worktree_whose_folder_was_deleted_is_taken_away_from_git_too(self):
        for label, forgotten in (("Git still has it", False), ("Git has forgotten it", True)):
            task = self.task(text="edit")
            self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))
            shutil.rmtree(self.state / f"worktrees/{task}-polish")
            if forgotten:
                self.git("worktree", "prune")
            with self.subTest(case=label):
                self.assertEqual(self.cli("worktree", "remove", task, "polish"), (0, ""))
                self.assertEqual(parallel.worktree_list(task), {})
                self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
                self.git("branch", "-D", f"nstack/{task}/polish")  # Git deletes no branch that a worktree has.

    def test_a_worktree_that_git_does_not_give_up_keeps_its_record(self):
        task = self.task(text="edit")
        self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))
        path = self.state / f"worktrees/{task}-polish"
        self.git("worktree", "lock", str(path))
        shutil.rmtree(path)
        self.assertEqual(self.cli("worktree", "remove", task, "polish")[0], 1)
        self.assertEqual(parallel.worktree_list(task), {"polish": str(path)})
        self.git("worktree", "unlock", str(path))
        self.assertEqual(self.cli("worktree", "remove", task, "polish"), (0, ""))
        self.assertEqual((parallel.worktree_list(task), len(self.git("worktree", "list").splitlines())), ({}, 1))

    def test_a_command_that_is_stopped_leaves_no_checkout_and_no_git(self):
        task, started, late = self.task(text="edit"), self.root / "started", self.root / "late"
        self.hook(f"touch {started}; sleep 2; touch {late}")
        running = subprocess.Popen([sys.executable, str(ROOT / "bin/nstack"), "worktree", "add", task, "polish"], cwd=self.root, stderr=subprocess.DEVNULL)
        while not started.exists() and running.poll() is None:
            time.sleep(0.02)
        running.terminate()
        self.assertEqual(running.wait(20), 143)
        self.agree(task, [])
        time.sleep(max(0, started.stat().st_mtime + 2.5 - time.time()))
        self.assertFalse(late.exists())

    def test_a_program_that_a_hook_leaves_in_the_background_holds_nothing_up(self):
        task = self.task(text="edit")
        self.hook("sleep 20 &")
        with patch.object(parallel, "GIT_SECONDS", 10):
            self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))

    def test_a_failure_does_not_touch_a_branch_that_was_there_before(self):
        task = self.task(text="edit")
        self.assertEqual(self.cli("worktree", "add", task, "polish"), (0, ""))
        folder = self.state / f"worktrees/{task}-polish"
        self.git("-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "work")
        self.assertEqual(self.cli("worktree", "remove", task, "polish"), (0, ""))
        code, error = self.cli("worktree", "add", task, "polish")
        self.assertEqual(code, 1)
        self.assertIn(f"Branch already exists: nstack/{task}/polish", error)
        self.assertEqual(self.git("log", "-1", "--format=%s", f"nstack/{task}/polish").strip(), "work")

    def test_a_program_learns_of_the_lock_only_while_it_is_held(self):
        seen = self.root / "seen"
        stub = self.root / "no-gbrain"
        stub.write_text(stub.read_text().replace("\n", f'\necho "$2 $NSTACK_LOCK_HELD" >> {seen}\n', 1))
        task = self.ready(("memory", "commit"))
        self.assertEqual(self.cli("memory", "commit", task, self.candidate(task)), (0, ""))
        self.assertEqual(seen.read_text().splitlines(), ["get_page ", f"put_page {self.state / 'tasks.lock'}"])


class EffectTests(LockCase):
    def test_nobody_replaces_or_closes_a_task_before_the_effect_of_a_command_is_over(self):
        for command, arguments in LOCKED.items():
            if command == ("parallel", "waves"):
                continue
            owner, name, is_effect = EFFECTS.get(command, (state, "_write", writes_state))
            for change in ("replace", "close"):
                task = self.ready(command)
                request = f"In the place of {task}"
                plan = {**self.plan("prose-polish", request, found=self.found), "supersedes": task}
                end = (lambda: state.save(plan, request)) if change == "replace" else (lambda: state.close(task, "later"))
                real, reached, go = getattr(owner, name), threading.Event(), threading.Event()

                def stop(*args, **options):
                    if is_effect(*args) and not reached.is_set():
                        reached.set()
                        go.wait(20)
                    return real(*args, **options)

                with self.subTest(command=command, change=change), patch.object(owner, name, stop):
                    working = self.pool.submit(self.call, command, arguments, task)
                    self.assertTrue(reached.wait(20), "the command has no effect")
                    ending = self.pool.submit(end)
                    try:
                        self.assertEqual(wait([ending], 0.2).done, set(), "the change did not wait for the effect")
                        # Saving the new task replaces the old one, before anything is written to the old one.
                        self.assertNotIn(task, [item["supersedes"] for item in state.every().values()])
                    finally:
                        go.set()
                    self.assertIn(working.result(20)[0], (0, 4) if command == ("budget", "check") else (0,))
                    ending.result(20)
                    self.assertEqual(state.get(task)["status"], "closed")
                for name_of_task, item in state.every().items():
                    if item["status"] != "closed":
                        state.close(name_of_task, "next case")
                self.cli("lock", "release", "gpu:0")


class VanishingTests(LockCase):
    def gone_when_read(self, name):
        folder, read = state.task_dir(self.task()), Path.read_text

        def late(path, *args, **options):
            if path == folder / name:
                shutil.rmtree(folder, ignore_errors=True)
            return read(path, *args, **options)

        return folder, patch.object(Path, "read_text", late)

    def test_no_command_stumbles_over_a_task_that_is_gone_when_it_is_read(self):
        other = self.task(text="edit")
        polish = ("plan", "Polish its first line", "--type", "prose-polish", "--reading", json.dumps(least("prose-polish")))
        for file, command in (("state.json", ("status",)), ("events.jsonl", ("status",)), ("state.json", ("retro",)), ("state.json", ("resume", other)), ("state.json", ("lock", "acquire", "gpu:0", "--task", other)),
                              ("state.json", ("step", "start", other, "polish")), ("state.json", (*polish, "--child-of", other, "--step", "polish"))):
            folder, vanishes = self.gone_when_read(file)
            with self.subTest(file=file, command=command[0]):
                with vanishes:
                    code, out, error = WritingCase.cli(self, *command, "--json")
                self.assertEqual((code, error, folder.exists()), (0, "", False))
                if command == ("status",):
                    self.assertIn(other, [item["task_id"] for item in json.loads(out)])

    def gone_after_the_listing(self):
        folder, iterdir = state.task_dir(self.task()), Path.iterdir

        def listed(path):
            entries = list(iterdir(path))
            if path == folder.parent:
                shutil.rmtree(folder, ignore_errors=True)
            return iter(entries)

        return folder, patch.object(Path, "iterdir", listed)

    def test_no_command_stumbles_over_a_task_whose_folder_is_gone_right_after_the_listing(self):
        other = self.task(text="edit")
        for command in (("status",), ("retro",), ("step", "start", other, "polish")):
            folder, vanishes = self.gone_after_the_listing()
            with self.subTest(command=command[0]), vanishes:
                self.assertEqual((self.cli(*command), folder.exists()), ((0, ""), False))

    def test_a_state_that_is_there_and_cannot_be_read_is_an_error(self):
        other = self.task(text="edit")
        for label, damage in (("half a state", lambda path: path.write_text("{")), ("a link that leads nowhere", lambda path: path.unlink() or path.symlink_to(self.root / "disk that is away"))):
            folder = state.task_dir(self.task())
            damage(folder / "state.json")
            for command in (("status",), ("retro",), ("step", "start", other, "polish")):
                with self.subTest(case=label, command=command[0]):
                    self.assertEqual(self.cli(*command)[0], 1)
            shutil.rmtree(folder)

    def test_a_folder_of_a_task_that_is_there_and_cannot_be_searched_is_an_error(self):
        other, folder, link = self.task(text="edit"), state.task_dir(self.task()), self.state / "tasks/20261228-000000-abcdef"
        for command in (("status",), ("retro",), ("step", "start", other, "polish")):
            for closed in (folder, folder.parent):
                with self.subTest(closed=closed.name, command=command[0]):
                    with self.unsearchable(closed):
                        self.assertEqual(self.cli(*command)[0], 1)
            with self.subTest(case="a link that leads nowhere", command=command[0]):
                link.symlink_to(self.root / "disk that is away")
                try:
                    self.assertEqual(self.cli(*command)[0], 1)
                finally:
                    link.unlink()
        self.assertEqual(self.cli("step", "start", other, "polish"), (0, ""))

    def test_a_state_with_the_id_of_another_task_is_an_error_and_hides_no_task(self):
        for label, change in (("whole", lambda item: None), ("damaged", lambda item: item.pop("task_type") and None)):
            misfiled, other = self.task(), self.task(text="edit")
            state.mutate(misfiled, lambda item: change(item) or item.update(task_id=other))
            for command in (("status",), ("retro",), ("step", "start", other, "polish")):
                with self.subTest(state=label, command=command[0]):
                    code, error = self.cli(*command)
                    self.assertEqual(code, 1)
                    self.assertIn(str(state.task_dir(misfiled)), error)
            shutil.rmtree(state.task_dir(misfiled))
            with self.subTest(state=label):
                self.assertEqual(self.cli("step", "start", other, "polish"), (0, ""))

    def test_an_entry_beside_the_tasks_that_is_no_folder_or_has_no_state_is_no_task(self):
        task, tasks = self.task(text="edit"), self.state / "tasks"
        (tasks / ".DS_Store").write_text("x")
        (tasks / "a link to a file").symlink_to(tasks / ".DS_Store")
        (tasks / "20261228-000000-abcdef").mkdir()
        self.assertEqual([item["task_id"] for item in json.loads(WritingCase.cli(self, "status", "--json")[1])], [task])
        self.assertEqual(self.cli("step", "start", task, "polish"), (0, ""))
        shutil.rmtree(tasks)
        self.assertEqual(json.loads(WritingCase.cli(self, "status", "--json")[1]), [])


class InputTests(LockCase):
    """A command reads what it was given before it takes the lock, and takes everything about the task under it."""

    def fed(self, command, content, change):
        """The answer of a command that waits for the content of the file it was given, when the task changes in the meantime."""
        file, read, asked, go = self.root / "input", Path.read_text, threading.Event(), threading.Event()
        file.write_text(content)

        def late(path, *args, **options):
            if path == file:
                asked.set()
                go.wait(20)
            return read(path, *args, **options)

        with patch.object(Path, "read_text", late):
            answer = self.pool.submit(self.cli, *(str(file) if x == "FILE" else f"@{file}" if x == "@FILE" else x for x in command))
            self.assertTrue(asked.wait(20), "the command does not read its input")
            change()
            go.set()
            return answer.result(20)

    def test_a_command_that_waits_for_its_input_works_for_the_task_as_it_is_afterwards(self):
        def replace(task): return lambda: self.task(old=task)
        def parent_replaced(task): return replace(state.get(task)["parent_task"])

        parent = self.task(text="edit")
        child = self.child(parent, "polish", text="edit")[1]
        for label, make, command, content, change in (
            ("repro", lambda: self.ready(("research", "repro")), ("research", "repro", TASK, "--commands-file", "FILE"), "python train.py\n", replace),
            ("waves", self.task, ("parallel", "waves", TASK, "--files-json", "FILE"), "{}", replace),
            ("waves of a child", lambda: child, ("parallel", "waves", TASK, "--files-json", "FILE"), "{}", parent_replaced),
            ("plan", self.task, ("plan", "Polish its first line", "--type", "prose-polish", "--reading", "@FILE", "--child-of", TASK, "--step", "polish"), json.dumps(least("prose-polish")), replace),
        ):
            task = make()
            with self.subTest(command=label):
                code, error = self.fed([task if x == TASK else x for x in command], content, change(task))
                self.assertEqual(code, 2, error)
                self.assertIn("replaced by a later plan", error)
                self.assertEqual(list(self.root.rglob("repro.json")), [])

    def test_a_record_goes_to_the_experiment_of_the_task_and_nowhere_else(self):
        task = self.ready(("research", "repro"))
        other = self.root / "exp-b"
        other.mkdir()
        (other / "experiment.toml").write_text("seeds = [777]\n")
        (other / "repro.json").write_text("theirs\n")
        spec = self.folder(task) / "experiment.toml"

        def change():
            # The other experiment exists, so the task keeps its own, whose seeds change in the meantime.
            self.assertEqual(self.cli("research", "init", task, "--dir", str(other))[0], 1)
            spec.write_text("seeds = [123]\n" + spec.read_text())

        self.assertEqual(self.fed(("research", "repro", task, "--commands-file", "FILE"), "python train.py\n", change), (0, ""))
        self.assertEqual((other / "repro.json").read_text(), "theirs\n")
        record = json.loads((self.folder(task) / "repro.json").read_text())
        self.assertEqual((record["seeds"], record["commands"]), ([123], ["python train.py"]))
        self.assertEqual(state.get(task)["research_dir"], str(self.folder(task)))

    def test_an_experiment_that_could_not_be_started_leaves_nothing_and_can_be_started_again(self):
        write = Path.write_text

        def halfway(path, text):
            write(path, text[:20])
            raise OSError("disk full")

        for label, failure in (("no file can be written", patch.object(Path, "write_text", side_effect=OSError("disk full"))), ("the template is cut short", patch.object(Path, "write_text", halfway)),
                               ("the state cannot be written", patch.object(state, "_write", side_effect=OSError("disk full"))), ("the event cannot be appended", patch.object(state, "_event", side_effect=OSError("disk full")))):
            task = self.ready(("research", "init"))
            command = ("research", "init"), (TASK, "--dir", FOLDER), task
            with self.subTest(case=label), failure:
                self.assertEqual(self.call(*command)[0], 1)
            with self.subTest(case=label):
                self.assertNotIn("research_dir", state.get(task))
                self.assertEqual(self.call(*command), (0, ""))
                self.assertEqual((state.get(task)["research_dir"], (self.folder(task) / "experiment.toml").read_text()), (str(self.folder(task)), research.TEMPLATE))
                # An experiment that exists is never touched.
                self.assertEqual(self.call(*command)[0], 1)
                self.assertTrue((self.folder(task) / "experiment.toml").exists())

    def test_a_link_that_leads_nowhere_is_neither_followed_nor_removed(self):
        # The folder of the second target exists, so writing through the link would work there.
        for target in (self.root / "disk that is away/experiment.toml", self.root / "elsewhere.toml"):
            task = self.ready(("research", "init"))
            spec = self.folder(task) / "experiment.toml"
            spec.parent.mkdir(parents=True)
            spec.symlink_to(target)
            with self.subTest(target=target.name):
                code, error = self.call(("research", "init"), (TASK, "--dir", FOLDER), task)
                self.assertEqual(code, 1)
                self.assertIn(f"Already exists: {spec}", error)
                self.assertEqual((os.readlink(spec), target.exists()), (str(target), False))
                self.assertNotIn("research_dir", state.get(task))

    def test_a_trial_that_waited_is_checked_against_the_frozen_files_when_it_is_written(self):
        trial = WORKS["research", "trial"]
        task = self.ready(("research", "trial"))
        journal = self.folder(task) / "trials.jsonl"
        with state.tasks_lock():
            answer = self.waiting(lambda: self.call(("research", "trial"), trial, task))
            (self.folder(task) / "eval.py").write_text("SCORE = 2\n")
        code, error = answer.result(20)
        self.assertEqual(code, 5)
        self.assertIn("Frozen files changed", error)
        self.assertEqual((journal.exists(), state.get(task)["experiment_results"]), (False, []))
        # After a new freeze in the meantime, the trial belongs to the new generation.
        with state.tasks_lock():
            answer = self.waiting(lambda: self.call(("research", "trial"), trial, task))
            with state.locked(task) as folder:
                research._freeze_locked(task, folder, True, "new evaluator")
        self.assertEqual(answer.result(20), (0, ""))
        self.assertEqual([json.loads(line)["freeze_generation"] for line in journal.read_text().splitlines()], [2])

    def test_a_result_is_not_recorded_when_a_frozen_file_changes_while_git_runs(self):
        for command in (("research", "trial"), ("research", "confirm")):
            task, git = self.ready(command), parallel.git

            def slow(*args, **options):
                (self.folder(task) / "eval.py").write_text("SCORE = 2\n")
                return git(*args, **options)

            with self.subTest(command=command):
                with patch.object(parallel, "git", slow):
                    code, error = self.call(command, WORKS[command], task)
                self.assertEqual(code, 5)
                self.assertIn("Frozen files changed", error)
                self.assertEqual(((self.folder(task) / "trials.jsonl").exists(), state.get(task)["experiment_results"]), (False, []))
                (self.folder(task) / "eval.py").write_text("SCORE = 1\n")
                self.assertEqual(self.call(command, WORKS[command], task), (0, ""))


if __name__ == "__main__":
    unittest.main()
