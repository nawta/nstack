"""The rule for the user's yes to a step that hands text to another model, stated a second time on purpose, so that the walk in `test_yes_walk.py` shares no blind spot with `nstack/`."""
from typing import NamedTuple

PARENT = "PARENT"


class Step(NamedTuple):
    edits: bool
    paid: bool


class Member(NamedTuple):
    parent_step: str | None
    steps: dict[str, Step]
    kind: str
    reading: dict


class Command(NamedTuple):
    action: str
    task: str
    step_or_approval: str = ""

    def __str__(self):
        return " ".join(filter(None, self))


class RunningStep(NamedTuple):
    task: str
    step: str


class Stands(NamedTuple):
    pass


class Ended(NamedTuple):
    why: str


class Record(NamedTuple):
    running: frozenset[RunningStep] = frozenset()
    closed: frozenset[str] = frozenset()
    yes: frozenset[tuple[str, Stands | Ended]] = frozenset()


def expected_after(members, record, command):
    action, task, step = command
    running, closed, yes = set(record.running), set(record.closed), dict(record.yes)

    def works_for(name, step):
        return task == PARENT and members[name].parent_step == step

    def in_the_attempt_of(step):
        return [name for name in members if members[task].steps[step].paid and (name == task or works_for(name, step))]

    def changed_by(step):
        above = members[task].parent_step
        within_the_parent = above and members[PARENT].steps[above].paid and RunningStep(PARENT, above) in running
        return [name for name in members if members[task].steps[step].edits and name not in in_the_attempt_of(step) and not (name == PARENT and within_the_parent)]

    def end(names, why):
        yes.update({name: Ended(why) for name in names if name in yes})

    if action == "approve" and any(own.paid for own in members[task].steps.values()):
        yes[task] = Stands()
    elif action == "start":
        running.add(RunningStep(task, step))
        end(changed_by(step), f"{task} started {step}")
    elif action in ("done", "fail"):
        running.remove(RunningStep(task, step))
        end(in_the_attempt_of(step), f"the attempt of {task} at {step} ended")
    elif action == "close":
        closed.add(task)
    elif action == "reopen":
        goes_on = sorted(each.step for each in running if each.task == task)
        middle = f" in the middle of {' and '.join(goes_on)}" if goes_on else ""
        why = f"{task} was reopened after it was {'closed' if task in closed else 'blocked'}{middle}"
        closed.discard(task)
        end([*(members if task == PARENT else [task]), *(name for step in goes_on for name in changed_by(step))], why)
    return Record(frozenset(running), frozenset(closed), frozenset(yes.items()))
