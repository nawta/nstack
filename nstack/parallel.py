"""Dependency waves, worktrees, and advisory resource leases."""
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager, nullcontext, suppress
from datetime import datetime, timezone
from pathlib import Path

from . import config, state
from .paths import home, state_root

STALE_HOURS = 12
# How many seconds Git may run, together with its hooks.
GIT_SECONDS = 300


def _overlap(left, right):
    for a in left:
        for b in right:
            if a == b or fnmatch.fnmatch(a, b) or fnmatch.fnmatch(b, a): return True
            prefix_a = a.split("*")[0]; prefix_b = b.split("*")[0]
            if prefix_a and prefix_b and (prefix_a.startswith(prefix_b) or prefix_b.startswith(prefix_a)) and ("*" in a or "*" in b): return True
    return False


def waves(task, files_json=None):
    mapping = json.loads(Path(files_json).read_text()) if files_json else {}
    with state.working(task) as item: steps = item["selected_skills"]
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


def git(*args, cwd=None):
    """What Git prints. When it does not finish in time, its hooks end with it.

    The output goes to files, because a program that a hook leaves in the background would keep a pipe open.
    """
    with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as errors:
        process = subprocess.Popen(["git", *args], cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=errors, start_new_session=True)
        try:
            code = process.wait(GIT_SECONDS)
        except BaseException as error:
            with suppress(OSError): os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            if not isinstance(error, subprocess.TimeoutExpired): raise
            raise ValueError(f"git {' '.join(args[:2])} did not finish within {GIT_SECONDS} seconds") from None
        out.seek(0); errors.seek(0)
        if code: raise ValueError(errors.read().strip() or "git failed")
        return out.read().strip()


def _worktree(task, step):
    state.task_dir(task)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", step): raise ValueError("Invalid step id")
    return state_root() / "worktrees" / f"{task}-{step}"


def worktree_add(task, step, base=None):
    with state.working(task, writes=step):
        path, branch, repository = _worktree(task, step), f"nstack/{task}/{step}", state_root().parent
        # Neither is there before, so whatever is there after a failure comes from this command.
        if path.exists(): raise ValueError(f"Worktree already exists: {path}")
        if git("branch", "--list", branch, cwd=repository): raise ValueError(f"Branch already exists: {branch}")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            git("worktree", "add", str(path), "-b", branch, base or "HEAD", cwd=repository)
            state.mutate(task, lambda s: s.setdefault("worktrees", {}).update({step: str(path)}), "worktree_add", step, {"path": str(path)})
        except BaseException:
            _discard(path, branch, repository)
            raise
        return {"path": str(path), "branch": branch}


def _discard(path, branch, repository):
    """Remove what `git worktree add` made before it failed. Git can fail after the checkout, for example in a hook, and it removes nothing when it is stopped."""
    shutil.rmtree(path, ignore_errors=True)
    for command in (("worktree", "remove", "--force", "--force", str(path)), ("branch", "-D", branch)):
        with suppress(ValueError): git(*command, cwd=repository)  # An error says that Git had not come this far.


def worktree_list(task):
    return state.get(task).get("worktrees", {})


def worktree_remove(task, step):
    with state.tasks_lock():
        path, repository = worktree_list(task).get(step), state_root().parent
        if not path: raise ValueError(f"No worktree for step: {step}")
        # The folder of a checkout can be gone while Git still lists it. After a run that stopped halfway, Git may not list it any more.
        if Path(path).exists() and git("status", "--porcelain", cwd=path): raise ValueError("Worktree has uncommitted changes")
        try:
            git("worktree", "remove", path, cwd=repository)
        except ValueError:
            if Path(path).exists() or f"worktree {path}" in git("worktree", "list", "--porcelain", cwd=repository).splitlines(): raise
        state.mutate(task, lambda s: s["worktrees"].pop(step), "worktree_remove", step)
        return {"removed": path}


def _lock_path(name):
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", name) or name in (".", ".."):
        raise ValueError("Invalid lock name")
    path = home() / ".nstack" / "locks" / f"{name}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    root = state_root()
    if path.name.lower() == state.tasks_file().name and root.exists() and root.samefile(path.parent):
        raise ValueError(f"A lease cannot have the name {name}, because {path} is the lock of the tasks")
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


def _holder(handle):
    handle.seek(0)
    return json.loads(handle.read() or "{}")


def _set_holder(handle, info=None):
    handle.seek(0); handle.truncate()
    if info: handle.write(json.dumps(info))
    handle.flush()


def _this_process(task, mode):
    return {"pid": os.getpid(), "task": task, "timestamp": datetime.now(timezone.utc).isoformat(), "mode": mode}


@contextmanager
def held_lock(name, timeout=0, task=None):
    """A real process-scoped fcntl lock for code that holds the context open."""
    with state.flock(_lock_path(name), timeout, f"Lock busy: {name}") as handle:
        old = _holder(handle)
        if _live(old) and old.get("pid") != os.getpid():
            raise ValueError(f"Lock leased by pid {old['pid']}: {name}")
        info = _this_process(task, "process")
        _set_holder(handle, info)
        try: yield info
        finally: _set_holder(handle)


def lock_acquire(name, timeout=None, task=None):
    """CLI lease: advisory metadata; release explicitly or after staleness. The task is a label, and one that names a saved task has to be able to work, also after the wait.

    A given timeout covers every wait of this command. Without one, it does not wait for the lease.
    """
    saved = state.every().get(task) if task else None
    if saved: state.permit(saved)
    path = _lock_path(name); deadline = time.monotonic() + (timeout or 0)
    left = lambda: max(0, deadline - time.monotonic())
    while True:
        with state.flock(path, left(), f"Lock busy: {name}") as handle:
            old = _holder(handle)
            if not _live(old):
                with state.working(task, timeout=None if timeout is None else left()) if saved else nullcontext():
                    info = _this_process(task, "cli_lease")
                    _set_holder(handle, info)
                return {"name": name, "holder": info, "advisory": True}
        if not left(): raise ValueError(f"Lock leased by pid {old['pid']}: {name}")
        time.sleep(0.05)


def lock_release(name):
    with state.flock(_lock_path(name)) as handle:
        old = _holder(handle)
        _set_holder(handle)
    return {"released": name, "previous_holder": old}


def lock_status():
    folder = home() / ".nstack" / "locks"
    result = {}
    for path in folder.glob("*.lock") if folder.exists() else []:
        try: info = json.loads(path.read_text() or "{}")
        except json.JSONDecodeError: info = {}
        result[path.stem] = {"holder": info, "active": _live(info)}
    return result
