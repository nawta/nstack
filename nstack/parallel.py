"""Dependency waves, worktrees, and advisory resource leases."""
import fcntl
import fnmatch
import json
import os
import re
import subprocess
import time
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path

from . import config, policy, state
from .paths import home, state_root

STALE_HOURS = 12


def _overlap(left, right):
    for a in left:
        for b in right:
            if a == b or fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a): return True
            prefix_a = a.split("*")[0]; prefix_b = b.split("*")[0]
            if prefix_a and prefix_b and (prefix_a.startswith(prefix_b) or prefix_b.startswith(prefix_a)) and ("*" in a or "*" in b): return True
    return False


def waves(task, files_json=None):
    item = state.get(task); steps = item["selected_skills"]
    state.permit(item)
    mapping = json.loads(Path(files_json).read_text()) if files_json else {}
    ids = [s["id"] for s in steps if s["id"] not in state.over(item)]
    deps = {name: set(state.prerequisites(steps, name)) for name in ids}
    if any(x not in item["step_status"] for x in mapping): raise ValueError("Unknown step in files mapping")
    result = []; remaining = set(ids)
    cap = config.load()["execution"]["max_parallel_agents"]
    if cap < 1: raise ValueError("max_parallel_agents must be positive")
    while remaining:
        ready = [x for x in ids if x in remaining and not deps[x] & remaining]
        if not ready: raise ValueError("Cycle in step requires")
        wave = []
        for step in ready:
            if len(wave) >= cap: break
            if all(not _overlap(mapping.get(step, []), mapping.get(other, [])) for other in wave): wave.append(step)
        result.append(wave); remaining.difference_update(wave)
    return {"waves": result}


def _git(*args, cwd=None):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if p.returncode: raise ValueError(p.stderr.strip() or "git failed")
    return p.stdout.strip()


def _worktree(task, step):
    state.task_dir(task)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", step): raise ValueError("Invalid step id")
    return state_root() / "worktrees" / f"{task}-{step}"


def worktree_add(task, step, base=None):
    with state.working(task, writes_files=True) as item:
        if step not in item["step_status"]: raise ValueError(f"Unknown step: {step}")
        policy.check_live(item, step)
        path = _worktree(task, step)
        if path.exists(): raise ValueError(f"Worktree already exists: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        branch = f"nstack/{task}/{step}"
        _git("worktree", "add", str(path), "-b", branch, base or "HEAD", cwd=state_root().parent)
        state.mutate(task, lambda s: s.setdefault("worktrees", {}).update({step: str(path)}), "worktree_add", step, {"path": str(path)})
        return {"path": str(path), "branch": branch}


def worktree_list(task):
    return state.get(task).get("worktrees", {})


def worktree_remove(task, step):
    path = state.get(task).get("worktrees", {}).get(step)
    if not path: raise ValueError(f"No worktree for step: {step}")
    if _git("status", "--porcelain", cwd=path): raise ValueError("Worktree has uncommitted changes")
    _git("worktree", "remove", path, cwd=state_root().parent)
    state.mutate(task, lambda s: s["worktrees"].pop(step), "worktree_remove", step)
    return {"removed": path}


def _lock_path(name):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", name) or name in (".", ".."):
        raise ValueError("Invalid lock name")
    path = home() / ".nstack" / "locks" / f"{name}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _live(info):
    if not info: return False
    try:
        age = time.time() - datetime.fromisoformat(info["timestamp"]).timestamp()
        if age > STALE_HOURS * 3600: return False
        if info.get("mode") == "cli_lease": return True
        os.kill(info["pid"], 0)
        return True
    except (ValueError, KeyError, ProcessLookupError, PermissionError): return False


@contextmanager
def held_lock(name, timeout=0, task=None):
    """A real process-scoped fcntl lock for code that holds the context open."""
    path = _lock_path(name); deadline = time.monotonic() + timeout
    with path.open("a+") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline: raise ValueError(f"Lock busy: {name}")
                time.sleep(0.05)
        handle.seek(0)
        old = json.loads(handle.read() or "{}")
        if _live(old) and old.get("pid") != os.getpid():
            fcntl.flock(handle, fcntl.LOCK_UN)
            raise ValueError(f"Lock leased by pid {old['pid']}: {name}")
        info = {"pid": os.getpid(), "task": task, "timestamp": datetime.now(timezone.utc).isoformat(), "mode": "process"}
        handle.seek(0);handle.truncate();handle.write(json.dumps(info));handle.flush()
        try: yield info
        finally:
            handle.seek(0);handle.truncate();handle.flush()
            fcntl.flock(handle, fcntl.LOCK_UN)


def lock_acquire(name, timeout=0, task=None):
    """CLI lease: advisory metadata; release explicitly or after staleness. The task is a label, and one that names a saved task has to be able to work, also after the wait."""
    saved = state.every().get(task) if task else None
    if saved: state.permit(saved)
    path = _lock_path(name); deadline = time.monotonic() + timeout
    while True:
        with path.open("a+") as handle:
            try: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if time.monotonic() >= deadline: raise ValueError(f"Lock busy: {name}")
                time.sleep(0.05);continue
            handle.seek(0); old = json.loads(handle.read() or "{}")
            if not _live(old):
                # No command that holds the lock of the tasks waits for a lease, so taking them in this order cannot block for good.
                with state.working(task) if saved else nullcontext():
                    info = {"pid": os.getpid(), "task": task, "timestamp": datetime.now(timezone.utc).isoformat(), "mode": "cli_lease"}
                    handle.seek(0);handle.truncate();handle.write(json.dumps(info));handle.flush()
                fcntl.flock(handle, fcntl.LOCK_UN)
                return {"name": name, "holder": info, "advisory": True}
            fcntl.flock(handle, fcntl.LOCK_UN)
        if time.monotonic() >= deadline: raise ValueError(f"Lock leased by pid {old['pid']}: {name}")
        time.sleep(0.05)


def lock_release(name):
    path = _lock_path(name)
    with path.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0); old = json.loads(handle.read() or "{}")
        handle.seek(0);handle.truncate();handle.flush()
        fcntl.flock(handle, fcntl.LOCK_UN)
    return {"released": name, "previous_holder": old}


def lock_status():
    folder = home() / ".nstack" / "locks"
    result = {}
    for path in folder.glob("*.lock") if folder.exists() else []:
        try: info = json.loads(path.read_text() or "{}")
        except json.JSONDecodeError: info = {}
        result[path.stem] = {"holder": info, "active": _live(info)}
    return result
