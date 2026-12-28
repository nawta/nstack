"""Walk the commands on a family of tasks, and hold each command against the rule for the user's yes to a step that hands text to another model.

The rule stands here a second time and reads nothing of `nstack/`. It keeps its own record of the commands that were accepted,
and FAMILIES says by hand which steps edit and which are paid. So it finds an event after which NStack should have ended a yes
and did not, and an event after which NStack ended a yes that stands.

python3 -m tests.test_yes_walk            the walk of the test suite, with what it saw
python3 -m tests.test_yes_walk 20000      up to 20000 states of each family
"""
import collections
import functools
import json
import os
import shutil
import sys
import unittest
from typing import NamedTuple
from unittest.mock import patch

from nstack import cli, registry, state
from nstack.adapters import gbrain
from tests.test_task_rule import RuleCase

PARENT, CHILD, SECOND = "PARENT", "CHILD", "SECOND"
MORE_STATES = None


class Step(NamedTuple):
    edits: bool
    paid: bool


class Member(NamedTuple):
    """A task of a family: the step of the parent that it works for, its steps that edit or are paid, and what it is planned from."""
    works_for: str | None
    steps: dict
    kind: str
    reading: dict


class Family(NamedTuple):
    states_in_the_suite: int
    members: dict


PAID = {"language": "en", "use": ["humanizer_academic"]}
POLISH = Member(None, {"polish": Step(edits=True, paid=True)}, "prose-polish", {"text": "edit", "document": "paper", **PAID})
FAMILIES = {
    "a child for the paid step of its parent": Family(700, {PARENT: POLISH, CHILD: POLISH._replace(works_for="polish")}),
    "a second child for another step of the parent": Family(300, {
        PARENT: Member(None, {"draft": Step(edits=True, paid=False), "polish": Step(edits=True, paid=True)}, "paper-draft", {"text": "edit", "polish": "edit", **PAID}),
        CHILD: POLISH._replace(works_for="polish"),
        SECOND: Member("draft", {"draft": Step(edits=True, paid=False), "polish": Step(edits=False, paid=True)}, "paper-draft", {"text": "edit", "polish": "propose", **PAID})}),
    "a writing child under an engineering parent": Family(300, {
        PARENT: Member(None, {"implement": Step(edits=True, paid=False)}, "feature", {}),
        CHILD: POLISH._replace(works_for="implement")}),
}


class Record(NamedTuple):
    """The steps that run, the tasks that are closed, and for each task that was given a yes why it no longer stands, or None while it stands."""
    running: frozenset = frozenset()
    closed: frozenset = frozenset()
    yes: frozenset = frozenset()


def after(members, record, action, task, step):
    """The record after an accepted command. A yes is for one attempt on the text as it stands."""
    running, closed, yes = set(record.running), set(record.closed), dict(record.yes)

    def works_for(name, step):
        return task == PARENT and members[name].works_for == step

    def in_the_attempt_of(step):
        """The tasks whose yes is for this attempt: the task of a paid step, and the child that works for this step."""
        return [name for name in members if members[task].steps[step].paid and (name == task or works_for(name, step))]

    def changed_by(step):
        """The tasks whose text this step may change, outside of the attempt that their yes is for."""
        above = members[task].works_for
        within_the_parent = above and members[PARENT].steps[above].paid and (PARENT, above) in running
        return [name for name in members if members[task].steps[step].edits and name not in in_the_attempt_of(step) and not (name == PARENT and within_the_parent)]

    def end(names, why):
        yes.update({name: why for name in names if name in yes})

    if action == "approve" and any(own.paid for own in members[task].steps.values()):
        yes[task] = None
    elif action == "start":
        running.add((task, step))
        end(changed_by(step), f"{task} started {step}")
    elif action in ("done", "fail"):
        running.remove((task, step))
        end(in_the_attempt_of(step), f"the attempt of {task} at {step} ended")
    elif action == "close":
        closed.add(task)
    elif action == "reopen":
        goes_on = sorted(name for owner, name in running if owner == task)
        middle = f" in the middle of {' and '.join(goes_on)}" if goes_on else ""
        why = f"{task} was reopened after it was {'closed' if task in closed else 'blocked'}{middle}"
        closed.discard(task)
        end([task, *(name for step in members[task].steps for name in in_the_attempt_of(step)), *(name for step in goes_on for name in changed_by(step))], why)
    return Record(frozenset(running), frozenset(closed), frozenset(yes.items()))


class Walk(NamedTuple):
    states: int
    commands: int
    paid_starts: int
    saw_every_state: bool
    shortest_way_to: dict

    def __str__(self):
        lines = [f"{self.states} states ({'all' if self.saw_every_state else 'there are more'}), {self.commands} commands, {self.paid_starts} starts of a paid step, {len(self.shortest_way_to)} violations"]
        for violation, way in self.shortest_way_to.items():
            lines += [f"  {violation}", *(f"      {' '.join(command)}" for command in way)]
        return "\n".join(lines)


class YesWalkTests(RuleCase):
    def plan_family(self, members):
        self.ids = {}

        def leave_the_steps_to_walk(item):
            item["step_status"].update({step: "skipped" for step in item["step_status"] if step not in member.steps})
            for step in item["selected_skills"]:
                step.update(brief="", invoke="", reason="")

        for name, member in members.items():
            if name != PARENT:
                code, self.ids[name], error = self.child(self.ids[PARENT], member.works_for, member.kind, **member.reading)
                self.assertEqual((code, error), (0, ""))
            else:
                self.ids[name] = self.task(member.kind, **member.reading) if member.reading else self.engineering(member.kind)
            state.mutate(self.ids[name], leave_the_steps_to_walk)

    def commands(self, members):
        """Each command as the rule reads it, and as a host types it. A forced start is a start that does not wait for the steps before it."""
        for name, member in members.items():
            task = self.ids[name]
            yield ("approve", name, "paid_api"), ("approve", task, "paid_api", "--by", "user")
            for step in member.steps:
                yield ("start", name, step), ("step", "start", task, step, "--force", "--note", "x")
                yield ("done", name, step), ("step", "done", task, step, "--unverified", "--note", "x")
                yield ("fail", name, step), ("step", "fail", task, step)
            yield ("close", name), ("close", task, "--reason", "x")
            yield ("reopen", name), ("reopen", task, "--reason", "x")

    def walk(self, members, most_states):
        """Run every command in every state, breadth-first."""
        self.plan_family(members)
        folders = {name: state.task_dir(task) for name, task in self.ids.items()}
        parser = cli.parser()
        commands = [(command, parser.parse_args(typed)) for command, typed in self.commands(members)]

        def read():
            return {name: (folder / "state.json").read_text() for name, folder in folders.items()}

        @functools.cache
        def what_decides(name, text):
            item, steps = json.loads(text), members[name].steps
            failures = tuple(min(item["failures_since_reopen"].get(step, 0), 2) for step in steps)
            return item["status"], str(item["block_reason"]), tuple(item["step_status"][step] for step in steps), failures, "paid_api" in item["approvals"]

        def holds_a_yes(name):
            return what_decides(name, disk[name])[-1]

        def now():
            return tuple(what_decides(name, text) for name, text in disk.items()), record

        disk, record, ran, paid_starts, shortest = read(), Record(), 0, 0, {}
        queue, seen = collections.deque([(disk, record, ())]), {now()}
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
                action, task, step = (*command, None)[:3]
                record = after(members, record_before, action, task, step)
                if action == "start" and members[task].steps[step].paid:
                    paid_starts += 1
                    if why := dict(record_before.yes).get(task, "nobody gave one"):
                        shortest.setdefault(f"{task} started {step} on a yes that no longer stands: {why}", (*way, command))
                for name, why in record.yes:
                    if why is None and not holds_a_yes(name):
                        shortest.setdefault(f"{' '.join(command)} ended the yes of {name}, which stands", (*way, command))
                # The reason tells two states apart only while the task still holds the yes.
                record = record._replace(yes=frozenset((name, why if why is None or holds_a_yes(name) else "it ended") for name, why in record.yes))
                if now() not in seen:
                    seen.add(now())
                    queue.append((disk, record, (*way, command)))
        for folder in folders.values():
            shutil.rmtree(folder)
        return Walk(len(seen), ran, paid_starts, not queue, shortest)

    @unittest.expectedFailure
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
