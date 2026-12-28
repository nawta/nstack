import copy
import fcntl
import json
import os
import shutil
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import policy, reading, registry
from .paths import state_root
from .text import fingerprint, visible


def _redact(value):
    from .adapters.gbrain import redact
    return redact(value)


# What `state set` and `state append` write. Every other field changes only through its own command, because the plan,
# the approvals, the step statuses and the records of a task decide what may happen next.
NOTES = ("requirements", "constraints", "acceptance_criteria", "design_decisions", "remaining_tasks")
# Evidence is only appended, so that a record that closed a step stays.
EVIDENCE = ("modified_files", "test_results", "review_findings")
# The words that call NStack on a host. They are not a part of the request.
CALLS = ("/nstack", "$nstack")
# What a command names that writes the files of an experiment, where another one names the step that it writes for.
EXPERIMENT = object()
# How many seconds a command waits for a lock that another command holds.
WAIT = 30
# The environment variable with the locks that a command holds, for the programs that it starts, and what it named when this process started.
MARK = "NSTACK_LOCK_HELD"
HELD_ABOVE = tuple(filter(None, os.environ.get(MARK, "").split(os.pathsep)))


class EvidenceError(ValueError):
    pass


class StepDependencyError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def task_dir(task_id, root=None):
    if not __import__("re").fullmatch(r"\d{8}-\d{6}-[0-9a-f]{6}", task_id):
        raise ValueError("Invalid task id")
    return (Path(root) if root else state_root()) / "tasks" / task_id


@contextmanager
def flock(path, timeout=None, busy=None):
    """Hold a file lock, or raise when it does not come free within `timeout` seconds. Nothing in NStack waits for a lock without an end."""
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + (WAIT if timeout is None else timeout)
    with path.open("a+") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise ValueError(busy or f"Another NStack command holds {path}. Try again when it has finished") from None
                time.sleep(0.02)
        yield handle


@contextmanager
def locked(task_id, root=None):
    directory = task_dir(task_id, root)
    with flock(directory / "lock"):
        yield directory


def tasks_file(root=None):
    return (Path(root) if root else state_root()).resolve() / "tasks.lock"


@contextmanager
def tasks_lock(root=None, timeout=None):
    """The one lock for what decides which task may work: saving, replacing, reopening, closing and blocking a task, and the status of a step.

    The commands that work write under it too, so what `permit` says holds until they are done. Take it before the lock of a task.
    A program that is started under it inherits the mark. An NStack command inside that program would wait for the command
    that waits for it, so it fails at once.
    """
    path = tasks_file(root)
    inside = str(path) in HELD_ABOVE
    busy = f"The NStack command that started this program holds {path} until the program ends. Run this command after it" if inside else None
    with flock(path, 0 if inside else timeout, busy):
        os.environ[MARK] = os.pathsep.join((*HELD_ABOVE, str(path)))
        try:
            yield
        finally:
            os.environ[MARK] = os.pathsep.join(HELD_ABOVE)


def _write(directory, value):
    target = directory / "state.json"
    temp = directory / f".state.{uuid.uuid4().hex}.tmp"
    try:
        with temp.open("w") as handle:
            json.dump(_redact(value), handle, indent=2)
            handle.write("\n")
            handle.flush(); os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def _event(directory, event_type, step=None, data=None):
    """Append an event to the log of a task, or raise and leave the log as it was.

    A line that could not be synced is there all the same, and `step done` would take it for evidence. No command can read a log with half a line.
    """
    entry = _redact({"ts":now(),"type":event_type,"step":step,"data":data or {}})
    log = directory / "events.jsonl"
    length = log.stat().st_size if log.exists() else 0
    try:
        with log.open("a") as handle:
            handle.write(json.dumps(entry) + "\n")
            handle.flush(); os.fsync(handle.fileno())
    except BaseException:
        if log.exists() and log.stat().st_size > length: os.truncate(log, length)
        raise


def get(task_id, root=None):
    path = task_dir(task_id, root) / "state.json"
    if not path.exists():
        raise ValueError(f"Task not found: {task_id}")
    return json.loads(path.read_text())


def every(root=None):
    """The state of every saved task, by task id. A new task that `_store` took away after it was listed here is left out. A state that is there and cannot be read raises."""
    states = {}
    for path in ((Path(root) if root else state_root()) / "tasks").glob("*/state.json"):
        try:
            item = json.loads(path.read_text())
        except FileNotFoundError:
            if os.path.lexists(path): raise
            continue
        states[item["task_id"]] = item
    return states


def request_id(request):
    words = request.split()
    return fingerprint(" ".join(words[1:] if words and words[0].lower() in CALLS else words))


def _same_request(one, other):
    if one.get("request_id") and other.get("request_id"):
        return one["request_id"] == other["request_id"]
    # A task of an earlier version has only the redacted text.
    return request_id(_redact(one["user_intent"])) == request_id(_redact(other["user_intent"]))


def mutate(task_id, callback, event_type="state_update", step=None, data=None, root=None):
    with locked(task_id, root) as directory:
        if not (directory / "state.json").exists():
            raise ValueError(f"Task not found: {task_id}")
        before = (directory / "state.json").read_text()
        state = json.loads(before)
        result = callback(state)
        state["updated_at"] = now()
        _write(directory, state)
        try:
            _event(directory, event_type, step or (data.get("step") if isinstance(data, dict) else None), data)
        except BaseException:
            # The state goes back with the log, so the caller can undo the rest and the user can run the command again.
            _write(directory, json.loads(before))
            raise
        return result if result is not None else state


def _new(plan, request, parent=None, parent_step=None):
    task_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    timestamp = now()
    steps = plan["steps"]
    return {"task_id":task_id,"task_type":plan["task_type"],"user_intent":request,"request_id":request_id(request),"requirements":[],"constraints":[],"acceptance_criteria":[],"current_phase":"planned","selected_skills":steps,"reading":plan.get("reading"),"target_id":fingerprint(plan["reading"]["target"]) if plan.get("reading") else None,"rules":reading.RULES if plan.get("reading") else None,"supersedes":plan.get("supersedes"),"design_decisions":[],"modified_files":[],"test_results":[],"review_findings":[],"experiment_results":[],"known_failures":[],"failures_since_reopen":{},"block_reason":None,"remaining_tasks":[],"unverified_done":[],"resource_budget":{"limits":{},"used":{},"unmeasured":[]},"approvals":{},"orchestrator_depth":parent["orchestrator_depth"]+1 if parent else 0,"parent_task":parent["task_id"] if parent else None,"parent_step":parent_step,"status":"active","created_at":timestamp,"updated_at":timestamp,"profile":plan["profile"],"host":plan["host"],"step_status":{s["id"]:"skipped" if s["status"]=="skipped" else "blocked" if s["status"]=="blocked" else "pending" for s in steps}}


def _store(item, root):
    with locked(item["task_id"], root) as directory:
        try:
            (directory / "checkpoints").mkdir(exist_ok=True)
            _write(directory, item)
            _event(directory, "created", data={"task_type": item["task_type"]})
            for action, given in item["approvals"].items():
                _event(directory, "approval", data={"action": action, "by": given["by"]})
        except BaseException:
            shutil.rmtree(directory)  # A saved task replaces the one that it supersedes, and nobody was told the id of this one.
            raise
    return item


def create(plan, request, root=None):
    """Save a plan next to whatever there is, as a task that replaces none and has no parent. `save` is the way that looks at the other tasks."""
    policy.check_stamp(plan, request)
    return _store(_new({**plan, "supersedes": None}, request), root)


def _family(task_id, tasks):
    """A task and the children that work for it, which have none of their own. They are replaced together."""
    return [task_id, *(name for name, item in tasks.items() if item["parent_task"] == task_id)]


def _successor(task_id, tasks):
    return next((name for name, other in tasks.items() if other.get("supersedes") == task_id), None)


def barred(item, tasks):
    """Why this task may never work again, or None. A task is replaced as soon as another one names it in `supersedes`."""
    name = item["task_id"]
    if later := _successor(name, tasks):
        return f"Task {name} was replaced by a later plan, {later}, and cannot run again"
    if item["parent_task"]:
        if item["parent_task"] not in tasks:
            return f"The parent of task {name} is gone"
        parent = tasks[item["parent_task"]]
        if parent["step_status"].get(item["parent_step"]) in policy.OVER:
            return f"Step {item['parent_step']} of the parent task is over, so its child {name} has no work left. If it is not closed yet, run nstack close {name} --reason R"
        if why := barred(parent, tasks):
            return why
    if item["task_type"] in reading.FIELDS and item.get("rules") != reading.RULES:
        return f"Task {name} was checked by other rules for writing plans than the ones of this version. Plan its request again with --supersedes {name}, and then the requests of its children with --child-of and the new task"
    return None


def _not_ready(parent, step):
    """Why no child may work for this step yet, as the error to raise, or None when it has its approvals and either runs or has every step before it over."""
    if parent["step_status"][step] != "running" and (unmet := _unmet(parent, step)):
        return StepDependencyError(f"Step {step} of the parent task {parent['task_id']} requires completed steps: {', '.join(unmet)}. Its child can work after them")
    if missing := policy.gate_check(parent, step):
        return policy.ApprovalRequired(f"Step {step} of the parent task {parent['task_id']} needs the user's approval for {', '.join(missing)} before its child can work. {policy.ask_user(parent['task_id'], *missing)}")
    return None


def refusal(item, tasks, during=("active",)):
    """Why this task may not start, schedule or do work now, as the error to raise, or None when it may.

    This is the one rule, and every command that starts, schedules or performs something asks it. `during` names the
    statuses in which the command makes sense: an approval is what leads out of a blocked task. Commands that show a
    task, write notes or evidence, end a running attempt, or clean up do not ask.
    """
    if why := barred(item, tasks):
        return policy.PolicyConflict(why)
    if item["status"] not in during:
        return policy.stopped(item)
    parent = tasks.get(item["parent_task"])
    return (refusal(parent, tasks) or _not_ready(parent, item["parent_step"])) if parent else None


def _running_edits(item):
    return [step for step, status in item["step_status"].items() if status == "running" and policy.might_change_files(_step(item, step))]


def _in_attempt(item, step):
    """Whether this step waited for the user's yes and its attempt runs."""
    return item["step_status"][step] == "running" and policy.needs_yes(_step(item, step))


def _covers(parent, step, child):
    """Whether this child works within the attempt of this parent step, so that one yes covers what either of them changes."""
    return (child["parent_task"], child["parent_step"]) == (parent["task_id"], step) and _in_attempt(parent, step)


def _reached(item, step, tasks):
    """The parent of a task, its children and the other children of its parent, whose text this running step may change outside of an attempt that covers both."""
    return [name for name in _family(item["parent_task"] or item["task_id"], tasks) if name != item["task_id"]
            and not _covers(tasks[name], item["parent_step"], item) and not _covers(item, step, tasks[name])]


def _end_yes(names, item, step, data, tasks, root):
    """End the user's yes in these tasks, and with the yes of a parent the one of each child for a step that waits for it, because both are for the attempt of that step.

    Every end of a yes goes through here. `item` is the task that a command changes, with `data` for its event, and the command
    writes it after this. The other tasks are written here, a child before its parent, so that after a crash in between the user
    is asked again. Their event names the task and its step, or no step when the task was reopened while no edit ran.
    """
    children = [name for name, other in tasks.items() if other["parent_task"] in names and policy.needs_yes(_step(tasks[other["parent_task"]], other["parent_step"]))]
    for name in dict.fromkeys([*children, *names]):
        if name == item["task_id"]:
            policy.end_yes(item, data)
        elif set(policy.USER_ONLY) & set(tasks[name]["approvals"]) and policy.any_step_needs_yes(tasks[name]):
            by = {"by_task": item["task_id"], "by_step": step}
            mutate(name, lambda s: policy.end_yes(s, by), "approval_ended", data=by, root=root)


def check_text_stands(item, root=None):
    """Raise when a step that runs may still change the text that the user would say yes to: a step of this task or of a child, outside an attempt that needs this yes."""
    tasks = every(root)
    for name in _family(item["task_id"], tasks):
        other = tasks[name]
        for step in _running_edits(other) if other["status"] != "closed" else ():
            if not _in_attempt(item, step if name == item["task_id"] else other["parent_step"]):
                raise policy.ApprovalRequired(f"Step {step} of task {name} runs and may change files, and a yes is for the text as it stands. Ask the user when that step is over. If its attempt was given up, end it with nstack step fail {name} {step} --note R")


def permit(item, root=None, during=("active",), writes=None):
    """Raise what `refusal` says, and refuse a command that writes in the project what no step may write.

    `writes` is EXPERIMENT for the files of an experiment, or the step whose files a worktree is for.
    """
    if error := refusal(item, every(root), during):
        raise error
    if writes is EXPERIMENT:
        if item["task_type"] in reading.FIELDS:
            raise policy.PolicyConflict(f"Task {item['task_id']} is a {item['task_type']} task, and no step of a writing plan runs an experiment. Plan the experiment as a task of its own with --type research")
    elif writes is not None:
        if writes not in item["step_status"]: raise ValueError(f"Unknown step: {writes}")
        policy.check_live(item, writes)
        if not _may_edit(item, writes): raise policy.PolicyConflict(f"Step {writes} of task {item['task_id']} may change no file, so it gets no worktree")


@contextmanager
def working(task_id, root=None, during=("active",), writes=None, timeout=None):
    """Hold a task that may work while a command writes for it, so that nobody replaces, closes or blocks it in the meantime.

    A command reads the files and streams that it was given, and waits for a lease or an answer, before it enters here.
    What it takes from the task, it takes in here.
    """
    with tasks_lock(root, timeout):
        item = get(task_id, root)
        permit(item, root, during, writes)
        yield item


def rivals(item, tasks, leaving=()):
    """The tasks for the same request that can still run, when this task or the other one is a writing task."""
    return [name for name, other in tasks.items() if name != item["task_id"] and name not in leaving and other["status"] in ("active", "blocked") and set(other["step_status"]) - over(other)
            and (item.get("reading") or other.get("reading")) and _same_request(item, other) and not barred(other, tasks)]


def lineage(parent_id, parent_step, tasks, old=None):
    """The parent and the parent step of a new task. A task that replaces a child works for the same step, unless the command names another one."""
    return (tasks[old]["parent_task"], tasks[old]["parent_step"]) if old and parent_id is None else (parent_id, parent_step)


def check_parent(parent_id, parent_step, tasks, leaving=()):
    """The parent of a new task. Refuses a parent that cannot take a child for this step."""
    if parent_id not in tasks:
        raise ValueError(f"Task not found: {parent_id}")
    if parent_id in leaving:
        raise ValueError("--supersedes cannot replace the parent of the new task")
    parent = tasks[parent_id]
    if error := refusal(parent, tasks):
        raise policy.PolicyConflict(f"The parent task cannot take a child. {error}")
    policy.check_lineage(parent, parent_step, [item for name, item in tasks.items() if name not in leaving and item["status"] in ("active", "blocked")])
    return parent


def save(plan, request, parent_id=None, parent_step=None, budget=None, approvals=None, root=None):
    """Save a plan as a new task and replace the task that it supersedes.

    Everything is checked first. Writing the new task is then the one step that replaces the old one, because `barred`
    reads it there. Closing the old task and its children after that only shows it.
    """
    policy.check_stamp(plan, request)
    with tasks_lock(root):
        tasks, old = every(root), plan.get("supersedes")
        leaving = []
        if old:
            if old not in tasks:
                raise ValueError(f"Task not found: {old}")
            if later := _successor(old, tasks):
                raise policy.PolicyConflict(f"Task {old} was already replaced by {later}. Add --supersedes {later} to replace that one")
            leaving = _family(old, tasks)
        parent_id, parent_step = lineage(parent_id, parent_step, tasks, old)
        parent = check_parent(parent_id, parent_step, tasks, leaving) if parent_id is not None else None
        if parent:
            policy.check_child(plan, parent, parent_step)
        item = _new(plan, request, parent, parent_step)
        if others := rivals(item, tasks, leaving):
            raise policy.PolicyConflict("A child needs a request of its own, for its part of the work" if parent_id in others else
                                        f"Task {others[0]} for the same request can still run. Add --supersedes {others[0]} to replace it with this plan")
        item["resource_budget"].update(budget or {})
        item["approvals"].update({action: {"by": "config", "at": now(), "note": note} for action, note in (approvals or {}).items()})
        _store(item, root)
        for name in leaving:
            mutate(name, lambda s: s.update(status="closed", block_reason=None), "superseded", data={"by": item["task_id"]}, root=root)
        return item


def dotted_get(state, path):
    value = state
    for part in path.split("."):
        value = value[int(part)] if isinstance(value,list) else value[part]
    return value


def _has_content(value, named=False):
    """Whether a finding says something. A number, true and false do so only under a key, as in {"issues": 0}."""
    if isinstance(value, str): return visible(value)
    if isinstance(value, list): return any(_has_content(item, named) for item in value)
    if isinstance(value, dict): return any(visible(key) and _has_content(item, True) for key, item in value.items())
    return named and value is not None


def _step(state, name):
    return next(step for step in state["selected_skills"] if step["id"] == name)


def _may_edit(state, name):
    """Whether a step may change files. A step of a writing plan may when it says so and its own field of the stored reading allows an edit."""
    step = _step(state, name)
    return "side_effects" not in step or "edits_files" in step["side_effects"] and (state.get("reading") or {}).get(step.get("grant")) in reading.EDITING


def dotted_update(task_id, path, value, append=False, root=None, step=None):
    if not (path.split(".")[0] in NOTES or append and path in EVIDENCE):
        raise policy.PolicyConflict(f"state {'append' if append else 'set'} does not write {path}. state set takes {', '.join(NOTES)}, and state append takes these and {', '.join(EVIDENCE)}. The plan, the approvals and the step statuses change only through plan, approve and step")
    if path == "review_findings" and not _has_content(value):
        raise EvidenceError("A finding is a text, or an object or list with content. If nothing was found, say what was checked and that no issues were found")
    if path == "modified_files" and not (isinstance(value, str) and visible(value) and "\0" not in value):
        raise EvidenceError("A changed file is a path. Append each file on its own")
    event_data = {"path": path}
    def change(state):
        if append:
            running = [key for key, status in state["step_status"].items() if status == "running"]
            if step is None and len(running) > 1: raise ValueError("Multiple steps running; state append requires --step")
            if step is not None and step not in running: raise ValueError(f"Evidence step is not running: {step!r}")
            owner = step or (running[0] if len(running) == 1 else None)
            event_data["step"] = owner
            if path == "modified_files" and not any(_may_edit(state, name) for name in ([owner] if owner else state["step_status"])):
                state.setdefault("unexpected_edits", []).append({"step": owner, "path": value, "at": now()})
        parts=path.split("."); target=state
        for part in parts[:-1]: target=target[int(part)] if isinstance(target,list) else target[part]
        key=parts[-1]
        if append:
            current=target[int(key)] if isinstance(target,list) else target[key]
            if not isinstance(current,list): raise ValueError(f"Not a list: {path}")
            current.append(value)
        elif isinstance(target,list): target[int(key)]=value
        else: target[key]=value
    return mutate(task_id,change,"state_append" if append else "state_set",step=event_data.get("step"),data=event_data,root=root)


def checkpoint(task_id, label=None, root=None):
    with locked(task_id,root) as directory:
        state=json.loads((directory/"state.json").read_text())
        folder=directory/"checkpoints";folder.mkdir(exist_ok=True)
        index=len(list(folder.glob("[0-9][0-9][0-9][0-9].json")))+1
        target=folder/f"{index:04d}.json"
        payload={"label":label,"at":now(),"state":copy.deepcopy(state)}
        temp=folder/f".{uuid.uuid4().hex}.tmp"
        temp.write_text(json.dumps(_redact(payload),indent=2)+"\n")
        os.replace(temp,target)
        _event(directory,"checkpoint",data={"path":str(target),"label":label})
        return str(target)


def step_transition(task_id, action, step, note=None, root=None, no_changes=False, unverified=False, force=False):
    if action not in ("start","done","fail","skip"):
        raise ValueError(f"Unknown step action: {action}")
    if (force or no_changes or unverified) and not visible(note or ""):
        raise EvidenceError("--force, --no-changes and --unverified need --note with the reason")
    data = {"note":note,"no_changes":no_changes,"force":force}
    def change(state):
        if step not in state["step_status"]: raise ValueError(f"Unknown step: {step}")
        current = state["step_status"][step]
        # A running attempt can be ended in any task, so that none is on record as running after its task lost the right to work.
        if (action, current) != ("fail", "running"): permit(state, root)
        allowed = {"start": ("pending", "failed"), "done": ("running",), "fail": ("running",), "skip": ("pending", "failed")}
        if current not in allowed[action]: raise ValueError(f"Cannot {action} step {step} from {current}")
        selected = _step(state, step)
        edits = policy.might_change_files(selected)
        if action == "start" and selected.get("capability") == policy.PANEL and not (state.get("reading") or {}).get("panel"):
            raise policy.PolicyConflict(f"Step {step} would send the paper to other models, and the reading of the task does not ask for it. Plan the request again with --supersedes {task_id}")
        if action in ("start", "done"): policy.require_user(state, selected)
        if action == "start":
            if edits and not _may_edit(state, step):
                raise policy.PolicyConflict(f"Step {step} would edit files, and the reading of the task does not allow it. Plan the request again with --supersedes {task_id}")
            unmet = _unmet(state, step)
            if unmet and not force: raise StepDependencyError(f"Step {step} requires completed steps: {', '.join(unmet)}; or use --force --note")
            parent, above = tasks.get(state["parent_task"]), state["parent_step"]
            if edits and parent and policy.needs_yes(_step(parent, above)) and not _in_attempt(parent, above):
                raise StepDependencyError(f"Step {above} of the parent task {parent['task_id']} waits with the user's yes for one attempt on the text as it stands. Its child can change files only within that attempt. Run nstack step start {parent['task_id']} {above} first")
        if action == "done":
            needed = set(selected.get("evidence", registry.capabilities().get(selected.get("capability"), {}).get("evidence", [])))
            history = events(task_id, root)
            start = max((i for i, event in enumerate(history) if event["type"] == "step_start" and event["step"] == step), default=-1)
            fields = {e["data"].get("path") for e in history[start + 1:] if e["type"] == "state_append" and e.get("step") == step}
            if "modified_files" in fields and not _may_edit(state, step):
                raise EvidenceError(f"Step {step} may change no file, and this attempt recorded a changed file. Undo the change, run nstack step fail {task_id} {step} --note <what happened>, and start the step again")
            if no_changes and "modified_files" in fields:
                raise EvidenceError(f"This attempt of step {step} recorded a changed file, so --no-changes does not fit")
            if not unverified and not no_changes and needed and not fields.intersection(needed):
                raise EvidenceError(f"Step {step} needs evidence after step start: append {' or '.join(sorted(needed))}; or use --unverified --note <why>")
            if no_changes and "modified_files" not in needed:
                raise EvidenceError("--no-changes applies only to steps that edit files")
            if unverified: state.setdefault("unverified_done", []).append({"step": step, "note": note, "at": now()})
        value={"start":"running","done":"done","fail":"failed","skip":"skipped"}[action]
        state["step_status"][step]=value
        state["current_phase"]=step
        # A yes is for one attempt on the text as it stands. It ends with an attempt that failed, and when another step starts that may change the text.
        ends_yes = action == "fail" if policy.needs_yes(selected) else action == "start" and edits and policy.any_step_needs_yes(state)
        reached = _reached(state, step, tasks) if action == "start" and edits else []
        _end_yes([*reached, task_id] if ends_yes else reached, state, step, data, tasks, root)
        if action=="fail":
            state["known_failures"].append({"step":step,"note":note,"at":now()})
            if "failures_since_reopen" not in state:
                # State written before this counter existed: rebuild it from the
                # failures recorded after the most recent reopen.
                history = events(task_id, root)
                last = max((i for i, e in enumerate(history) if e["type"] == "reopened"), default=-1)
                rebuilt = {}
                for e in history[last + 1:]:
                    if e["type"] == "step_fail": rebuilt[e["step"]] = rebuilt.get(e["step"], 0) + 1
                state["failures_since_reopen"] = rebuilt
            counts = state["failures_since_reopen"]
            counts[step] = counts.get(step, 0) + 1
            if counts[step]>=2 and state["status"]=="active":
                state["status"]="blocked"
                state["block_reason"]={"kind":"failures","step":step}
    with tasks_lock(root):
        tasks=every(root)
        result=mutate(task_id,change,"unverified_done" if action == "done" and unverified else "step_"+action,step,data,root)
    if action=="fail" and result.get("block_reason")=={"kind":"failures","step":step}: checkpoint(task_id,"second failure",root)
    return result


def approve(task_id,action,by,note=None,root=None):
    if action not in policy.ACTIONS: raise ValueError(f"Unknown approval action: {action}")
    if action in policy.USER_ONLY and by != "user": raise policy.ApprovalRequired(f"{action} takes only the user's own approval, not one by {by}. {policy.ask_user(task_id, action)}")
    with working(task_id, root, during=("active", "blocked")) as item:
        # Reopening ends the approval, so a yes that is recorded before it would be lost.
        if action in policy.USER_ONLY and item["status"] == "blocked" and (item["block_reason"] or {}).get("kind") != "gate": raise policy.stopped(item)
        if action in policy.USER_ONLY and policy.any_step_needs_yes(item): check_text_stands(item, root)
        return mutate(task_id,lambda s:s["approvals"].update({action:{"by":by,"at":now(),"note":note or ""}}),"approval",data={"action":action,"by":by,"note":note or ""},root=root)


def events(task_id,root=None):
    try: text=(task_dir(task_id,root)/"events.jsonl").read_text()
    except FileNotFoundError: return []
    return [json.loads(line) for line in text.splitlines()]


def prerequisites(steps, step):
    """Every step that has to be over before this one, also behind a step that was skipped or forced."""
    requires = {s["id"]: s.get("requires", []) for s in steps}
    found = list(requires[step])
    for name in found:  # The list grows while it is read.
        found.extend(x for x in requires.get(name, []) if x not in found)
    return found


def over(state):
    return {name for name, status in state["step_status"].items() if status in policy.OVER}


def _unmet(state, step):
    return [name for name in prerequisites(state["selected_skills"], step) if name not in over(state)]


def next_step(state):
    status = state["step_status"]
    ready = [s["id"] for s in state["selected_skills"] if status[s["id"]] in ("failed", "pending") and not _unmet(state, s["id"])]
    return next((name for name in ready if status[name] == "failed"), ready[0] if ready else None)


def summary(task_id,root=None):
    state=get(task_id,root); ev=events(task_id,root)
    counts={v:list(state["step_status"].values()).count(v) for v in ("pending","running","done","failed","skipped","blocked")}
    points=list((task_dir(task_id,root)/"checkpoints").glob("[0-9][0-9][0-9][0-9].json"))
    error=refusal(state,every(root))
    next_id=None if error else next_step(state)
    return {"task_id":task_id,"task_type":state["task_type"],"status":state["status"],"cannot_run":str(error) if error else None,"unexpected_edits":state.get("unexpected_edits",[]),"phase":state["current_phase"],"step_counts":counts,"failures":state["known_failures"][-5:],"unverified_done":state.get("unverified_done",[]),"last_events":ev[-5:],"next_step":next_id,"next_action":"retry" if next_id and state["step_status"][next_id]=="failed" else "start" if next_id else None,"last_checkpoint":str(sorted(points)[-1]) if points else None}


def list_tasks(hours=24,root=None):
    result=[]
    for state in every(root).values():
        ev=events(state["task_id"],root)
        stamp=ev[-1]["ts"] if ev else state["updated_at"]
        stale=state["status"]=="active" and (datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()>hours*3600
        result.append({"task_id":state["task_id"],"task_type":state["task_type"],"status":state["status"],"stale":stale,"updated_at":stamp})
    return sorted(result,key=lambda x:x["task_id"])


def close(task_id,reason,root=None):
    with tasks_lock(root):
        return mutate(task_id,lambda s:s.update(status="closed",block_reason=None),"closed",data={"reason":reason},root=root)


def reopen(task_id, reason, root=None):
    if not visible(reason or ""): raise ValueError("reopen requires --reason")
    data = {"reason": reason}
    def change(s):
        if why := barred(s, tasks): raise policy.PolicyConflict(why)
        if s["status"] not in ("blocked", "closed"): raise ValueError("Task is already active")
        if s["parent_task"]: policy.check_lineage(tasks[s["parent_task"]], s["parent_step"], [x for x in tasks.values() if x["task_id"] != task_id and x["status"] in ("active", "blocked")])
        if others := rivals(s, tasks): raise policy.PolicyConflict(f"Task {others[0]} for the same request can still run. Close it first, or plan the request again with --supersedes {others[0]}")
        s["status"] = "active"
        s["block_reason"] = None
        s["failures_since_reopen"] = {}
        for key, value in s["step_status"].items():
            if value == "blocked": s["step_status"][key] = "pending"
        # Nobody knows what happened to the text while the task did not run, and no child of it could work either. An edit that was running goes on from here without another start.
        edits = _running_edits(s)
        _end_yes([*_family(task_id, tasks), *(name for step in edits for name in _reached(s, step, tasks))], s, next(iter(edits), None), data, tasks, root)
    with tasks_lock(root):
        tasks = every(root)
        return mutate(task_id, change, "reopened", data=data, root=root)
