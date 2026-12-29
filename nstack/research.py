"""Research records and frozen evaluation guards."""
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from . import parallel, state


class ResearchError(ValueError):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


TEMPLATE = '''question = ""
hypotheses = [] # Each hypothesis must be falsifiable and state an expected direction.
baselines = []
controls = []
ablations = []
seeds = [1, 2]
stop_rule = ""

[metric]
name = ""
direction = "minimize" # minimize or maximize
definition = ""

[splits]
train = ""
dev = ""
test = ""
test_locked = true

[statistics]
test = ""
alpha = 0.05
correction = ""
min_effect = ""
power_note = ""

[budget]
gpu_hours = 0
max_trials = 20
wall_minutes = 120

[evaluator]
files = []
'''


def _git(*args):
    try:
        return parallel.git(*args)
    except ValueError:
        return None


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def directory(task):
    return Path(state.get(task).get("research_dir") or state.task_dir(task) / "research")


def init(task, given=None):
    with state.working(task, writes=state.EXPERIMENT):
        path = Path(given).resolve() if given else directory(task)
        spec = path / "experiment.toml"
        path.mkdir(parents=True, exist_ok=True)
        try:
            spec.touch(exist_ok=False)  # This also refuses a link that leads nowhere, which the user made.
        except FileExistsError:
            raise ResearchError(f"Already exists: {spec}") from None
        try:
            spec.write_text(TEMPLATE)
            if given:
                state.mutate(task, lambda s: s.update(research_dir=str(path)), "research_directory")
        except BaseException:
            spec.unlink(missing_ok=True)  # This call made it, and it would stop the next try.
            raise
        return {"path": str(spec)}


def spec(task):
    path = directory(task) / "experiment.toml"
    return path, tomllib.loads(path.read_text())


def validate(task):
    _, data = spec(task)
    issues = []
    for key in ("question", "hypotheses", "stop_rule"):
        if not data.get(key): issues.append(f"{key} is required")
    if data.get("hypotheses") and (not isinstance(data["hypotheses"], list) or
                                   not all(isinstance(x, str) and x.strip() for x in data["hypotheses"])):
        issues.append("hypotheses must be a list of nonempty statements")
    for key in ("name", "direction", "definition"):
        if not data.get("metric", {}).get(key): issues.append(f"metric.{key} is required")
    if data.get("metric", {}).get("direction") not in ("minimize", "maximize"):
        issues.append("metric.direction must be minimize or maximize")
    for key in ("train", "dev", "test"):
        if not data.get("splits", {}).get(key): issues.append(f"splits.{key} is required")
    if data.get("splits", {}).get("test_locked") is not True: issues.append("splits.test_locked must be true")
    if not (data.get("controls") or data.get("baselines")): issues.append("a control or baseline is required")
    if data.get("statistics", {}).get("test") and len(set(data.get("seeds", []))) < 2:
        issues.append("statistics.test requires at least two seeds")
    for key in ("test", "alpha", "correction", "min_effect", "power_note"):
        if key not in data.get("statistics", {}): issues.append(f"statistics.{key} is required")
    for key in ("gpu_hours", "max_trials", "wall_minutes"):
        if key not in data.get("budget", {}): issues.append(f"budget.{key} is required")
    if not data.get("evaluator", {}).get("files"): issues.append("evaluator.files must list evaluation code and data manifests")
    return {"valid": not issues, "problems": issues}


def _files(task, data):
    base = Path.cwd().resolve()
    files = [directory(task) / "experiment.toml"]
    for name in data["evaluator"]["files"]:
        path = (base / name).resolve()
        if not path.is_file(): raise ResearchError(f"Evaluator file missing: {name}")
        files.append(path)
    return files


def freeze(task, refreeze=False, reason=None):
    with state.working(task, writes=state.EXPERIMENT), state.locked(task) as task_folder:
        return _freeze_locked(task, task_folder, refreeze, reason)


def _freeze_locked(task, task_folder, refreeze, reason):
    checked = validate(task)
    if not checked["valid"]: raise ResearchError("; ".join(checked["problems"]))
    folder = directory(task)
    target = folder / "freeze.json"
    if target.exists() and not (refreeze and reason): raise ResearchError("Already frozen; use --refreeze --reason R")
    if refreeze and not reason: raise ResearchError("--refreeze requires --reason")
    _, data = spec(task)
    record = {"timestamp": state.now(), "git_commit": _git("rev-parse", "HEAD"),
              "files": {str(p): _sha(p) for p in _files(task, data)}}
    if target.exists():
        previous = json.loads(target.read_text())
        record["generation"] = previous.get("generation", 1) + 1
        def mark_refreeze(item):
            item.setdefault("research_refreezes", []).append({"at": state.now(), "reason": reason})
            for trial_record in item["experiment_results"]:
                trial_record["pre_refreeze"] = True
            journal = folder / "trials.jsonl"
            if journal.exists():
                records = [json.loads(line) for line in journal.read_text().splitlines()]
                for trial_record in records: trial_record["pre_refreeze"] = True
                temp = folder / ".trials.refreeze.tmp"
                temp.write_text("".join(json.dumps(x) + "\n" for x in records))
                os.replace(temp, journal)
        item = json.loads((task_folder / "state.json").read_text())
        mark_refreeze(item)
        item["updated_at"] = state.now()
        state._write(task_folder, item)
        state._event(task_folder, "research_refreeze", data={"reason": reason})
    else: record["generation"] = 1
    target.write_text(json.dumps(record, indent=2) + "\n")
    return record


def verify_frozen(task):
    target = directory(task) / "freeze.json"
    if not target.exists(): raise ResearchError("Research is not frozen")
    record = json.loads(target.read_text())
    changed = [name for name, expected in record["files"].items()
               if not Path(name).is_file() or _sha(name) != expected]
    if changed: raise ResearchError("Frozen files changed: " + ", ".join(changed), 5)
    return {"ok": True, "generation": record.get("generation", 1)}


def _append_locked(task_folder, folder, record):
    item = json.loads((task_folder / "state.json").read_text())
    record = state._redact(record)
    with (folder / "trials.jsonl").open("a") as handle:
        handle.write(json.dumps(record) + "\n")
        handle.flush(); os.fsync(handle.fileno())
    item["experiment_results"].append(record)
    item["updated_at"] = state.now()
    state._write(task_folder, item)
    state._event(task_folder, "research_trial", data={"phase": record["phase"], "split": record["split"]})
    return item["experiment_results"]


def trial(task, hypothesis, phase, split, metric, seed=None, status="keep", commit=None, note=None):
    if split != "dev": raise ResearchError("trial only accepts the dev split; use research confirm for test")
    if phase not in ("exploratory", "confirmatory"): raise ResearchError("Invalid phase")
    if status not in ("keep", "discard", "crash"): raise ResearchError("Invalid status")
    with state.working(task, writes=state.EXPERIMENT), state.locked(task) as task_folder:
        # Git takes a while, and an editor does not ask for the lock. So Git comes first, and nothing slow comes between the hashes and the record.
        commit = commit or _git("rev-parse", "HEAD")
        generation = verify_frozen(task)["generation"]
        _, data = spec(task)
        if hypothesis not in data["hypotheses"]: raise ResearchError(f"Unknown hypothesis: {hypothesis}")
        record = {"timestamp": state.now(), "hypothesis": hypothesis, "phase": phase, "split": split,
                  "metric": float(metric), "seed": seed, "status": status, "commit": commit,
                  "note": note, "freeze_generation": generation}
        count = sum(x["split"] == "dev" for x in _append_locked(task_folder, directory(task), record))
    limit = data["budget"]["max_trials"]
    return {"trial": record, "trial_count": count, "max_trials": limit,
            "warning": "max_trials exceeded" if count > limit else None}, 4 if count > limit else 0


def confirm(task, metric, seeds=None):
    with state.working(task, writes=state.EXPERIMENT), state.locked(task) as task_folder:
        return _confirm_locked(task, task_folder, metric, seeds)


def _confirm_locked(task, task_folder, metric, seeds):
    commit = _git("rev-parse", "HEAD")  # Before the hashes, as in a trial.
    frozen = verify_frozen(task)
    item = json.loads((task_folder / "state.json").read_text())
    approval = item["approvals"].get("final_test_set")
    if not approval or approval.get("by") != "user": raise ResearchError("final_test_set requires user approval", 3)
    folder = directory(task)
    journal = folder / "trials.jsonl"
    journal_rows = [json.loads(line) for line in journal.read_text().splitlines()] if journal.exists() else []
    test_rows = [x for x in journal_rows if x.get("split") == "test" and x.get("freeze_generation") == frozen["generation"]]
    if test_rows:
        if not any(x.get("split") == "test" and x.get("freeze_generation") == frozen["generation"] for x in item["experiment_results"]):
            item["experiment_results"].append(test_rows[0])
            item["updated_at"] = state.now()
            state._write(task_folder, item)
            state._event(task_folder, "research_trial_recovered", data={"freeze_generation": frozen["generation"]})
        raise ResearchError("Test result already recorded for this freeze")
    if any(x.get("split") == "test" and x.get("freeze_generation") == frozen["generation"]
           for x in item["experiment_results"]): raise ResearchError("Test result already recorded for this freeze")
    record = {"timestamp": state.now(), "hypothesis": None, "phase": "confirmatory", "split": "test",
              "metric": float(metric), "seeds": seeds or [], "status": "keep", "commit": commit,
              "freeze_generation": frozen["generation"]}
    _append_locked(task_folder, folder, record)
    return record


def summary(task, all_generations=False):
    _, data = spec(task)
    freeze_path = directory(task) / "freeze.json"
    generation = json.loads(freeze_path.read_text()).get("generation", 1) if freeze_path.exists() else 1
    if all_generations:
        return {"current_generation": generation, "generations": {str(g): _summary_rows(task, data, g) for g in sorted({x.get("freeze_generation", 1) for x in state.get(task)["experiment_results"]} | {generation})}}
    return _summary_rows(task, data, generation)


def _summary_rows(task, data, generation):
    rows = [x for x in state.get(task)["experiment_results"] if x.get("freeze_generation", 1) == generation]
    counts = {phase: {status: sum(x["phase"] == phase and x["status"] == status for x in rows)
                      for status in ("keep", "discard", "crash")}
              for phase in ("exploratory", "confirmatory")}
    best = {}
    for hypothesis in data["hypotheses"]:
        values = [x["metric"] for x in rows if x["split"] == "dev" and x["hypothesis"] == hypothesis and x["status"] != "crash"]
        if values: best[hypothesis] = min(values) if data["metric"]["direction"] == "minimize" else max(values)
    failed = [h for h in data["hypotheses"] if h not in best or all(x["status"] != "keep" for x in rows if x["hypothesis"] == h)]
    warnings = []
    if any(len({x.get("seed") for x in rows if x["hypothesis"] == h and x["split"] == "dev"}) < 2 for h in best): warnings.append("single seed")
    if (directory(task) / "freeze.json").exists() and json.loads((directory(task) / "freeze.json").read_text()).get("generation", 1) > 1: warnings.append("refreeze happened")
    if counts["confirmatory"]["keep"] + counts["confirmatory"]["discard"] + counts["confirmatory"]["crash"] == 0: warnings.append("confirmatory count 0")
    return {"freeze_generation": generation, "counts": counts, "best_dev_by_hypothesis": best, "failed_hypotheses": failed,
            "test_result_exists": any(x["split"] == "test" for x in rows), "warnings": warnings,
            "statistics": "No p-values are computed; statistical review is planned."}


def repro(task, commands_file=None, config_glob=None):
    root = Path.cwd()
    files = {}
    for pattern in ("uv.lock", "requirements*.txt", "pyproject.toml"):
        for path in root.glob(pattern): files[str(path)] = _sha(path)
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], capture_output=True, text=True) if __import__("shutil").which("nvidia-smi") else None
    configs = {path: path.read_text() for path in (sorted(root.glob(config_glob)) if config_glob else [])}
    result = {"python": sys.version, "platform": platform.platform(), "files_sha256": files,
              "git_commit": _git("rev-parse", "HEAD"), "git_dirty": bool(_git("status", "--porcelain")),
              "untracked_count": len((_git("ls-files", "--others", "--exclude-standard") or "").splitlines()),
              "gpu": gpu.stdout.strip() if gpu and gpu.returncode == 0 else "unavailable", "cpu_count": os.cpu_count(),
              "commands": Path(commands_file).read_text().splitlines() if commands_file else []}
    with state.working(task, writes=state.EXPERIMENT):
        spec_path, data = spec(task)
        issues = []
        checked = 0
        for key, value in data.get("hyperparameters", {}).items():
            for path, text in configs.items():
                found = re.search(r"(?m)^\s*" + re.escape(key) + r"\s*[:=]\s*([^\s#]+)", text)
                if found: checked += 1
                if found and found.group(1).strip('"\'').lower() != str(value).lower():
                    issues.append(f"{path}: {key}={found.group(1)} differs from experiment.toml {value}")
        result |= {"seeds": data.get("seeds", []), "status": "issues" if issues else "ok" if checked else "unknown", "checked_hyperparameters": checked, "issues": issues}
        spec_path.with_name("repro.json").write_text(json.dumps(result, indent=2) + "\n")
    return result
