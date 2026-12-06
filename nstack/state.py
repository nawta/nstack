import copy
import fcntl
import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .paths import state_root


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
            json.dump(value, handle, indent=2)
            handle.write("\n")
            handle.flush(); os.fsync(handle.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def _event(directory, event_type, step=None, data=None):
    entry = {"ts":now(),"type":event_type,"step":step,"data":data or {}}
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
        _event(directory, event_type, step, data)
        return result if result is not None else state


def create(plan, request, parent=None, parent_step=None, root=None):
    task_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    timestamp = now()
    steps = plan["steps"]
    state = {"task_id":task_id,"task_type":plan["task_type"],"user_intent":request,"requirements":[],"constraints":[],"acceptance_criteria":[],"current_phase":"planned","selected_skills":steps,"design_decisions":[],"modified_files":[],"test_results":[],"experiment_results":[],"known_failures":[],"remaining_tasks":[],"resource_budget":{"limits":{},"used":{},"unmeasured":[]},"approvals":{},"orchestrator_depth":parent["orchestrator_depth"]+1 if parent else 0,"parent_task":parent["task_id"] if parent else None,"parent_step":parent_step,"status":"active","created_at":timestamp,"updated_at":timestamp,"profile":plan["profile"],"host":plan["host"],"step_status":{s["id"]:"skipped" if s["status"]=="skipped" else "blocked" if s["status"]=="blocked" else "pending" for s in steps}}
    with locked(task_id, root) as directory:
        (directory / "checkpoints").mkdir(exist_ok=True)
        _write(directory,state)
        _event(directory,"created",data={"task_type":plan["task_type"]})
    return state


def dotted_get(state, path):
    value = state
    for part in path.split("."):
        value = value[int(part)] if isinstance(value,list) else value[part]
    return value


def dotted_update(task_id, path, value, append=False, root=None):
    def change(state):
        parts=path.split("."); target=state
        for part in parts[:-1]: target=target[int(part)] if isinstance(target,list) else target[part]
        key=parts[-1]
        if append:
            current=target[int(key)] if isinstance(target,list) else target[key]
            if not isinstance(current,list): raise ValueError(f"Not a list: {path}")
            current.append(value)
        elif isinstance(target,list): target[int(key)]=value
        else: target[key]=value
    return mutate(task_id,change,"state_append" if append else "state_set",data={"path":path},root=root)


def checkpoint(task_id, label=None, root=None):
    with locked(task_id,root) as directory:
        state=json.loads((directory/"state.json").read_text())
        folder=directory/"checkpoints";folder.mkdir(exist_ok=True)
        index=len(list(folder.glob("[0-9][0-9][0-9][0-9].json")))+1
        target=folder/f"{index:04d}.json"
        payload={"label":label,"at":now(),"state":copy.deepcopy(state)}
        temp=folder/f".{uuid.uuid4().hex}.tmp"
        temp.write_text(json.dumps(payload,indent=2)+"\n")
        os.replace(temp,target)
        _event(directory,"checkpoint",data={"path":str(target),"label":label})
        return str(target)


def step_transition(task_id, action, step, note=None, root=None):
    if action not in ("start","done","fail","skip"):
        raise ValueError(f"Unknown step action: {action}")
    def change(state):
        if step not in state["step_status"]: raise ValueError(f"Unknown step: {step}")
        value={"start":"running","done":"done","fail":"failed","skip":"skipped"}[action]
        state["step_status"][step]=value
        state["current_phase"]=step
        if action=="fail":
            state["known_failures"].append({"step":step,"note":note,"at":now()})
            if sum(x["step"]==step for x in state["known_failures"])>=2: state["status"]="blocked"
    result=mutate(task_id,change,"step_"+action,step,{"note":note},root)
    if result["status"]=="blocked": checkpoint(task_id,"second failure",root)
    return result


def approve(task_id,action,by,note=None,root=None):
    from .policy import ACTIONS
    if action not in ACTIONS: raise ValueError(f"Unknown approval action: {action}")
    return mutate(task_id,lambda s:s["approvals"].update({action:{"by":by,"at":now(),"note":note or ""}}),"approval",data={"action":action,"by":by},root=root)


def events(task_id,root=None):
    path=task_dir(task_id,root)/"events.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def next_step(state):
    done={s for s,v in state["step_status"].items() if v in ("done","skipped")}
    return next((s["id"] for s in state["selected_skills"] if state["step_status"][s["id"]]=="pending" and all(r in done for r in s["requires"])),None)


def summary(task_id,root=None):
    state=get(task_id,root); ev=events(task_id,root)
    counts={v:list(state["step_status"].values()).count(v) for v in ("pending","running","done","failed","skipped","blocked")}
    points=list((task_dir(task_id,root)/"checkpoints").glob("[0-9][0-9][0-9][0-9].json"))
    return {"task_id":task_id,"task_type":state["task_type"],"status":state["status"],"phase":state["current_phase"],"step_counts":counts,"failures":state["known_failures"][-5:],"last_events":ev[-5:],"next_step":next_step(state),"last_checkpoint":str(sorted(points)[-1]) if points else None}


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
    return mutate(task_id,lambda s:s.update(status="closed"),"closed",data={"reason":reason},root=root)
