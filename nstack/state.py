import copy
import fcntl
import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import policy, registry
from .paths import state_root


def _redact(value):
    from .adapters.gbrain import redact
    return redact(value)


# What `state set` and `state append` write. Every other field changes only through its own command, because the plan,
# the approvals, the step statuses and the records of a task decide what may happen next.
NOTES = ("requirements", "constraints", "acceptance_criteria", "design_decisions", "remaining_tasks")
# Evidence is only appended, so that a record that closed a step stays.
EVIDENCE = ("modified_files", "test_results", "review_findings")
REPLACED = "This task was replaced by a later plan of the same request and cannot run again"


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
def locked(task_id, root=None):
    directory = task_dir(task_id, root)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "lock").open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield directory
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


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
    entry = _redact({"ts":now(),"type":event_type,"step":step,"data":data or {}})
    with (directory / "events.jsonl").open("a") as handle:
        handle.write(json.dumps(entry) + "\n")
        handle.flush(); os.fsync(handle.fileno())


def get(task_id, root=None):
    path = task_dir(task_id, root) / "state.json"
    if not path.exists():
        raise ValueError(f"Task not found: {task_id}")
    return json.loads(path.read_text())


def mutate(task_id, callback, event_type="state_update", step=None, data=None, root=None):
    with locked(task_id, root) as directory:
        if not (directory / "state.json").exists():
            raise ValueError(f"Task not found: {task_id}")
        state = json.loads((directory / "state.json").read_text())
        result = callback(state)
        state["updated_at"] = now()
        _write(directory, state)
        _event(directory, event_type, step or (data.get("step") if isinstance(data, dict) else None), data)
        return result if result is not None else state


def create(plan, request, parent=None, parent_step=None, root=None):
    task_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    timestamp = now()
    steps = plan["steps"]
    state = {"task_id":task_id,"task_type":plan["task_type"],"user_intent":request,"requirements":[],"constraints":[],"acceptance_criteria":[],"current_phase":"planned","selected_skills":steps,"reading":plan.get("reading"),"supersedes":plan.get("supersedes"),"design_decisions":[],"modified_files":[],"test_results":[],"review_findings":[],"experiment_results":[],"known_failures":[],"failures_since_reopen":{},"block_reason":None,"remaining_tasks":[],"unverified_done":[],"resource_budget":{"limits":{},"used":{},"unmeasured":[]},"approvals":{},"orchestrator_depth":parent["orchestrator_depth"]+1 if parent else 0,"parent_task":parent["task_id"] if parent else None,"parent_step":parent_step,"status":"active","created_at":timestamp,"updated_at":timestamp,"profile":plan["profile"],"host":plan["host"],"step_status":{s["id"]:"skipped" if s["status"]=="skipped" else "blocked" if s["status"]=="blocked" else "pending" for s in steps}}
    with locked(task_id, root) as directory:
        (directory / "checkpoints").mkdir(exist_ok=True)
        _write(directory,state)
        _event(directory,"created",data={"task_type":plan["task_type"]})
    return state


def create_child(plan, request, parent_id, parent_step, root=None):
    with locked(parent_id, root) as directory:
        parent = json.loads((directory / "state.json").read_text())
        children = [get(x["task_id"], root) for x in list_tasks(root=root) if x["status"] in ("active", "blocked")]
        policy.check_lineage(parent, parent_step, children)
        if parent["status"] != "active":
            raise policy.PolicyConflict("Parent task is not active")
        return create(plan, request, parent, parent_step, root)


def dotted_get(state, path):
    value = state
    for part in path.split("."):
        value = value[int(part)] if isinstance(value,list) else value[part]
    return value


def _has_content(value, named=False):
    """Whether a finding says something. A number, true and false do so only under a key, as in {"issues": 0}."""
    if isinstance(value, str): return bool(value.strip())
    if isinstance(value, list): return any(_has_content(item, named) for item in value)
    if isinstance(value, dict): return any(key.strip() and _has_content(item, True) for key, item in value.items())
    return named and value is not None


def dotted_update(task_id, path, value, append=False, root=None, step=None):
    if not (path.split(".")[0] in NOTES or append and path in EVIDENCE):
        raise policy.PolicyConflict(f"state {'append' if append else 'set'} does not write {path}. state set takes {', '.join(NOTES)}, and state append takes these and {', '.join(EVIDENCE)}. The plan, the approvals and the step statuses change only through plan, approve and step")
    if path == "review_findings" and not _has_content(value):
        raise EvidenceError("A finding is a text, or an object or list with content. If nothing was found, say what was checked and that no issues were found")
    if path == "modified_files" and not (isinstance(value, str) and value.strip()):
        raise EvidenceError("A changed file is a path. Append each file on its own")
    event_data = {"path": path}
    def change(state):
        if append:
            running = [key for key, status in state["step_status"].items() if status == "running"]
            if step is None and len(running) > 1: raise ValueError("Multiple steps running; state append requires --step")
            owner = step or (running[0] if len(running) == 1 else None)
            if step and step not in running: raise ValueError("Evidence step is not running")
            event_data["step"] = owner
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
    if (force or no_changes or unverified) and not (note or "").strip():
        raise EvidenceError("--force, --no-changes and --unverified need --note with the reason")
    def change(state):
        if step not in state["step_status"]: raise ValueError(f"Unknown step: {step}")
        if state.get("superseded"): raise policy.PolicyConflict(REPLACED)
        if state["status"] != "active": raise ValueError("Task is blocked or closed; run nstack reopen TASK --reason R")
        current = state["step_status"][step]
        allowed = {"start": ("pending", "failed"), "done": ("running",), "fail": ("running",), "skip": ("pending", "failed")}
        if current not in allowed[action]: raise ValueError(f"Cannot {action} step {step} from {current}")
        selected = next(s for s in state["selected_skills"] if s["id"] == step)
        if action in ("start", "done"): policy.require_user(state, selected)
        if action == "start":
            unmet = _unmet(state, step)
            if unmet and not force: raise StepDependencyError(f"Step {step} requires completed steps: {', '.join(unmet)}; or use --force --note")
        if action == "done":
            needed = set(selected.get("evidence", registry.capabilities().get(selected.get("capability"), {}).get("evidence", [])))
            if not unverified and not no_changes:
                history = events(task_id, root)
                start = max(i for i, event in enumerate(history) if event["type"] == "step_start" and event["step"] == step)
                fields = {e["data"].get("path") for e in history[start + 1:] if e["type"] == "state_append" and e.get("step") == step}
                if needed and not fields.intersection(needed):
                    raise EvidenceError(f"Step {step} needs evidence after step start: append {' or '.join(sorted(needed))}; or use --unverified --note <why>")
            if no_changes and "modified_files" not in needed:
                raise EvidenceError("--no-changes applies only to steps that edit files")
            if unverified: state.setdefault("unverified_done", []).append({"step": step, "note": note, "at": now()})
        value={"start":"running","done":"done","fail":"failed","skip":"skipped"}[action]
        state["step_status"][step]=value
        state["current_phase"]=step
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
            if counts[step]>=2:
                state["status"]="blocked"
                state["block_reason"]={"kind":"failures","step":step}
    result=mutate(task_id,change,"unverified_done" if action == "done" and unverified else "step_"+action,step,{"note":note,"no_changes":no_changes,"force":force},root)
    if result["status"]=="blocked": checkpoint(task_id,"second failure",root)
    return result


def approve(task_id,action,by,note=None,root=None):
    if action not in policy.ACTIONS: raise ValueError(f"Unknown approval action: {action}")
    if action in policy.USER_ONLY and by != "user": raise policy.ApprovalRequired(f"{action} takes only the user's own approval, not one by {by}. {policy.ask_user(task_id, action)}")
    return mutate(task_id,lambda s:s["approvals"].update({action:{"by":by,"at":now(),"note":note or ""}}),"approval",data={"action":action,"by":by},root=root)


def events(task_id,root=None):
    path=task_dir(task_id,root)/"events.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def prerequisites(steps, step):
    """Every step that has to be over before this one, also behind a step that was skipped or forced."""
    requires = {s["id"]: s.get("requires", []) for s in steps}
    found = list(requires[step])
    for name in found:  # The list grows while it is read.
        found.extend(x for x in requires.get(name, []) if x not in found)
    return found


def over(state):
    return {name for name, status in state["step_status"].items() if status in ("done", "skipped")}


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
    next_id=next_step(state) if state["status"]=="active" else None
    return {"task_id":task_id,"task_type":state["task_type"],"status":state["status"],"phase":state["current_phase"],"step_counts":counts,"failures":state["known_failures"][-5:],"unverified_done":state.get("unverified_done",[]),"last_events":ev[-5:],"next_step":next_id,"next_action":"retry" if next_id and state["step_status"][next_id]=="failed" else "start" if next_id else None,"last_checkpoint":str(sorted(points)[-1]) if points else None}


def list_tasks(hours=24,root=None):
    folder=(Path(root) if root else state_root())/"tasks"
    if not folder.exists(): return []
    result=[]
    for path in folder.glob("*/state.json"):
        state=json.loads(path.read_text()); ev=events(state["task_id"],root)
        stamp=ev[-1]["ts"] if ev else state["updated_at"]
        stale=state["status"]=="active" and (datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()>hours*3600
        result.append({"task_id":state["task_id"],"task_type":state["task_type"],"status":state["status"],"stale":stale,"updated_at":stamp})
    return sorted(result,key=lambda x:x["task_id"])


def close(task_id,reason,root=None):
    return mutate(task_id,lambda s:s.update(status="closed",block_reason=None),"closed",data={"reason":reason},root=root)


def supersede(task_id, root=None):
    """Close a task for good, because a corrected plan takes its place."""
    return mutate(task_id,lambda s:s.update(status="closed",block_reason=None,superseded=True),"superseded",root=root)


def planned_before(plan, request, root=None):
    """Tasks for the same request that can still run, when this plan or theirs is a writing plan."""
    tasks = [get(x["task_id"], root) for x in list_tasks(root=root) if x["status"] in ("active", "blocked")]
    return [s["task_id"] for s in tasks if s["user_intent"] == _redact(request) and (plan.get("reading") or s.get("reading")) and set(s["step_status"]) - over(s)]


def reopen(task_id, reason, root=None):
    if not reason: raise ValueError("reopen requires --reason")
    def change(s):
        if s.get("superseded"): raise policy.PolicyConflict(REPLACED)
        if s["status"] not in ("blocked", "closed"): raise ValueError("Task is already active")
        s["status"] = "active"
        s["block_reason"] = None
        s["failures_since_reopen"] = {}
        for key, value in s["step_status"].items():
            if value == "blocked": s["step_status"][key] = "pending"
    return mutate(task_id, change, "reopened", data={"reason": reason}, root=root)
