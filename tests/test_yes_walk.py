import ast
import collections
import functools
import json
import math
import os
import shutil
import sys
import unittest
from pathlib import Path
from typing import NamedTuple
from unittest.mock import patch

from nstack import cli, policy, registry, state
from nstack.adapters import gbrain
from tests import yes_rule
from tests.test_task_rule import RuleCase
from tests.yes_rule import PARENT, Command, Ended, Member, Record, Stands, Step, expected_after

CHILD, SECOND = "CHILD", "SECOND"
MORE_STATES = None
EVERY_STATE = math.inf


class Family(NamedTuple):
    states_in_the_suite: float
    members: dict[str, Member]


PAID = {"language": "en", "use": ["humanizer_academic"]}
POLISH = Member(None, {"polish": Step(edits=True, paid=True)}, "prose-polish", {"text": "edit", "document": "paper", **PAID})
FAMILIES = {
    "a child for the paid step of its parent": Family(700, {PARENT: POLISH, CHILD: POLISH._replace(parent_step="polish")}),
    "a second child for another step of the parent": Family(400, {
        PARENT: Member(None, {"draft": Step(edits=True, paid=False), "polish": Step(edits=True, paid=True)}, "paper-draft", {"text": "edit", "polish": "edit", **PAID}),
        CHILD: POLISH._replace(parent_step="polish"),
        SECOND: Member("draft", {"draft": Step(edits=True, paid=False), "polish": Step(edits=False, paid=True)}, "paper-draft", {"text": "edit", "polish": "propose", **PAID})}),
    "a writing child under an engineering parent": Family(EVERY_STATE, {
        PARENT: Member(None, {"implement": Step(edits=True, paid=False)}, "feature", {}),
        CHILD: POLISH._replace(parent_step="implement")}),
}


class CommandForBoth(NamedTuple):
    for_the_rule: Command
    for_the_command_line: tuple[str, ...]


class OnDisk(NamedTuple):
    status: str
    block_reason: str
    steps: tuple[str, ...]
    failures: tuple[int, ...]
    has_an_approval: bool
    approval_counts: bool


class Walk(NamedTuple):
    states_found: int
    states_with_every_command_run: int
    commands: int
    paid_starts: int
    shortest_way_to: dict

    def __str__(self):
        lines = [f"{self.states_found} states found, every command run in {self.states_with_every_command_run} of them, {self.commands} commands, {self.paid_starts} starts of a paid step, {len(self.shortest_way_to)} violations"]
        for violation, way in self.shortest_way_to.items():
            lines += [f"  {violation}", *(f"      {command}" for command in way)]
        return "\n".join(lines)


class YesRuleTests(unittest.TestCase):
    def test_the_rule_is_stated_without_a_look_at_nstack(self):
        imports = [node for node in ast.walk(ast.parse(Path(yes_rule.__file__).read_text(encoding="utf-8"))) if isinstance(node, (ast.Import, ast.ImportFrom))]
        modules = {name for node in imports for name in ([alias.name for alias in node.names] if isinstance(node, ast.Import) else ["." * node.level + (node.module or "")])}
        self.assertEqual({name for name in modules if name.split(".")[0] not in sys.stdlib_module_names}, set())


class YesWalkTests(RuleCase):
    def plan_family(self, members):
        self.ids = {}

        def leave_the_steps_to_walk(item):
            item["step_status"].update({step: "skipped" for step in item["step_status"] if step not in member.steps})
            for step in item["selected_skills"]:
                step.update(brief="", invoke="", reason="")

        for name, member in members.items():
            if name != PARENT:
                code, self.ids[name], error = self.child(self.ids[PARENT], member.parent_step, member.kind, **member.reading)
                self.assertEqual((code, error), (0, ""))
            else:
                self.ids[name] = self.task(member.kind, **member.reading) if member.reading else self.engineering(member.kind)
            state.mutate(self.ids[name], leave_the_steps_to_walk)

    def commands(self, members):
        for name, member in members.items():
            task = self.ids[name]
            yield CommandForBoth(Command("approve", name, "paid_api"), ("approve", task, "paid_api", "--by", "user"))
            for step in member.steps:
                yield CommandForBoth(Command("start", name, step), ("step", "start", task, step, "--force", "--note", "x"))
                yield CommandForBoth(Command("done", name, step), ("step", "done", task, step, "--unverified", "--note", "x"))
                yield CommandForBoth(Command("fail", name, step), ("step", "fail", task, step))
            yield CommandForBoth(Command("close", name), ("close", task, "--reason", "x"))
            yield CommandForBoth(Command("reopen", name), ("reopen", task, "--reason", "x"))

    def walk(self, members, most_states):
        self.plan_family(members)
        folders = {name: state.task_dir(task) for name, task in self.ids.items()}
        parser = cli.parser()
        commands = [(both.for_the_rule, parser.parse_args(both.for_the_command_line)) for both in self.commands(members)]

        def read():
            return {name: (folder / "state.json").read_text() for name, folder in folders.items()}

        @functools.cache
        def what_decides(name, text):
            item, steps = json.loads(text), members[name].steps
            failures = tuple(min(item["failures_since_reopen"].get(step, 0), 2) for step in steps)
            return OnDisk(item["status"], str(item["block_reason"]), tuple(item["step_status"][step] for step in steps), failures, "paid_api" in item["approvals"], policy.approved(item, "paid_api"))

        def without_the_reasons_that_tell_no_states_apart(record, found):
            return record._replace(yes=frozenset((name, Ended("it ended") if isinstance(yes, Ended) and not found[name].has_an_approval else yes) for name, yes in record.yes))

        def state_to_visit(disk, record):
            found = {name: what_decides(name, text) for name, text in disk.items()}
            return tuple(found.values()), without_the_reasons_that_tell_no_states_apart(record, found)

        disk, ran_every_command, ran, paid_starts, shortest = read(), 0, 0, 0, {}
        queue, seen = collections.deque([(disk, Record(), ())]), {state_to_visit(disk, Record())}
        while queue and len(seen) < most_states:
            before, record_before, way = queue.popleft()
            for command, typed in commands:
                for name, folder in folders.items():
                    if disk[name] is not before[name]:
                        (folder / "state.json").write_text(before[name])
                        (folder / "events.jsonl").unlink(missing_ok=True)
                        shutil.rmtree(folder / "checkpoints", ignore_errors=True)
                disk, ran = before, ran + 1
                try:
                    cli.run(typed)
                except ValueError:
                    self.assertEqual(read(), before, f"{command} was refused and changed something")
                    continue
                disk = {name: before[name] if text == before[name] else text for name, text in read().items()}
                record = expected_after(members, record_before, command)
                if command.action == "start" and members[command.task].steps[command.step_or_approval].paid:
                    paid_starts += 1
                    yes = dict(record_before.yes).get(command.task, Ended("nobody gave one"))
                    if isinstance(yes, Ended):
                        shortest.setdefault(f"{command.task} started {command.step_or_approval} on a yes that no longer stands: {yes.why}", (*way, command))
                for name, yes in record.yes:
                    if isinstance(yes, Stands) and not what_decides(name, disk[name]).approval_counts:
                        shortest.setdefault(f"{command} ended the yes of {name}, which stands", (*way, command))
                reached = state_to_visit(disk, record)
                if reached not in seen:
                    seen.add(reached)
                    queue.append((disk, record, (*way, command)))
            ran_every_command += 1
        for folder in folders.values():
            shutil.rmtree(folder)
        return Walk(len(seen), ran_every_command, ran, paid_starts, shortest)

    def test_a_yes_ends_when_its_attempt_or_its_text_is_over_and_at_no_other_time(self):
        no_sync, no_redaction, one_read = patch.object(os, "fsync", lambda handle: None), patch.object(gbrain, "redact", lambda value: value), patch.object(registry, "load", functools.cache(registry.load))
        with no_sync, no_redaction, one_read:
            for name, (states_in_the_suite, members) in FAMILIES.items():
                with self.subTest(family=name):
                    walk = self.walk(members, MORE_STATES or states_in_the_suite)
                    if __name__ == "__main__":
                        print(f"\n{name}: {walk}")
                    self.assertGreater(walk.paid_starts, 0)
                    self.assertEqual(walk.shortest_way_to, {}, f"\n{walk}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        MORE_STATES = int(sys.argv.pop(1))
    unittest.main()
