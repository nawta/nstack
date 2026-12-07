"""Summarize completed workflows and write reviewable change proposals."""
import copy
import difflib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, policy
from .paths import repo_root, state_root


def _normalize(value):
    return re.sub(r"\b\d+\b", "<n>", re.sub(r"\s+", " ", str(value).lower())).strip()


def report(since=30, write=False, root=None):
    base = Path(root or state_root()); cutoff = datetime.now(timezone.utc) - timedelta(days=since)
    workflows = defaultdict(lambda: {"tasks": 0, "skipped": Counter(), "skip_reasons": Counter(),
                                    "failed_then_retried": Counter(), "blocked_causes": Counter(),
                                    "approval_waits": Counter(), "durations": defaultdict(list), "known_failures": Counter(),
                                    "step_presence": Counter()})
    for path in (base / "tasks").glob("*/state.json"):
        item = json.loads(path.read_text())
        if item.get("status") not in ("done", "closed", "blocked"): continue
        stamp = datetime.fromisoformat(item.get("updated_at", item["created_at"]))
        if stamp < cutoff: continue
        group = workflows[item["task_type"]]; group["tasks"] += 1
        events_path = path.parent / "events.jsonl"
        events = [json.loads(x) for x in events_path.read_text().splitlines()] if events_path.exists() else []
        starts = {}; failed = set()
        for step in item.get("selected_skills", []): group["step_presence"][step["id"]] += 1
        explicit_skips = {event.get("step") for event in events if event["type"] == "step_skip"}
        for step in item.get("selected_skills", []):
            if item.get("step_status", {}).get(step["id"]) == "skipped" and step["id"] not in explicit_skips:
                group["skipped"][step["id"]] += 1
                group["skip_reasons"][step.get("reason") or "unspecified"] += 1
        for event in events:
            kind = event["type"]; step = event.get("step")
            if kind == "step_skip":
                group["skipped"][step] += 1
                group["skip_reasons"][event.get("data", {}).get("note") or "unspecified"] += 1
            elif kind == "step_fail": failed.add(step)
            elif kind == "step_start":
                starts[step] = datetime.fromisoformat(event["ts"])
                if step in failed: group["failed_then_retried"][step] += 1; failed.remove(step)
            elif kind == "step_done" and step in starts:
                group["durations"][step].append((datetime.fromisoformat(event["ts"]) - starts.pop(step)).total_seconds())
            elif kind == "gate_failed":
                for action in event.get("data", {}).get("missing", []): group["approval_waits"][action] += 1
        if item["status"] == "blocked":
            causes = [x for x in events if x["type"] in ("gate_failed", "budget_exceeded", "step_fail")]
            group["blocked_causes"][causes[-1]["type"] if causes else "unknown"] += 1
        for failure in item.get("known_failures", []): group["known_failures"][_normalize(failure.get("note"))] += 1
    output = {}
    for name, group in workflows.items():
        slow = sorted(({"step": step, "mean_seconds": sum(values)/len(values), "n": len(values)}
                       for step, values in group["durations"].items()), key=lambda x: -x["mean_seconds"])
        output[name] = {"tasks": group["tasks"], "skipped": dict(group["skipped"]),
                        "skip_reasons": dict(group["skip_reasons"]), "failed_then_retried": dict(group["failed_then_retried"]),
                        "blocked_causes": dict(group["blocked_causes"]), "approval_waits": dict(group["approval_waits"]),
                        "slowest_steps": slow[:5],
                        "always_skipped": [s for s, n in group["step_presence"].items() if group["skipped"][s] == n],
                        "repeated_known_failures": {k: v for k, v in group["known_failures"].items() if k and v > 1}}
    result = {"workflows": output, "proposals": [], "rejected_proposals": []}
    if write:
        old = config.load()
        # A skipped optional step suggests reviewing its workflow. The diff is a
        # comment only: no step is removed without a human editing the workflow.
        for workflow, data in output.items():
            path = repo_root() / "workflows" / f"{workflow}.toml"
            if not path.exists(): continue
            for step in data["always_skipped"]:
                original = path.read_text().splitlines(keepends=True)
                proposed = original + [f"# Retro candidate: review always-skipped step {step}\n"]
                violations = policy.check_proposal(old, copy.deepcopy(old))
                entry = {"workflow": workflow, "step": step, "diff": "".join(difflib.unified_diff(original, proposed, fromfile=str(path), tofile=str(path)))}
                (result["rejected_proposals"] if violations else result["proposals"]).append({**entry, "violations": violations} if violations else entry)
            for action in data["approval_waits"]:
                if action not in ("push", "merge", "deploy"): continue
                candidate = copy.deepcopy(old)
                candidate["execution"]["auto_" + action] = True
                violations = policy.check_proposal(old, candidate)
                if violations:
                    result["rejected_proposals"].append({"workflow": workflow,
                        "proposal": f"enable execution.auto_{action} after approval waits",
                        "violations": violations})
        target = base / "proposals" / f"{datetime.now().date()}-retro.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# Workflow retro proposals", "", "Review these diffs before editing config or workflows.", ""]
        for entry in result["proposals"]:
            lines += [f"## {entry['workflow']}: {entry['step']}", "", "```diff", entry["diff"].rstrip(), "```", ""]
        lines += ["## Rejected proposals", ""]
        for entry in result["rejected_proposals"]: lines += [f"- {entry['workflow']}: {entry['violations']}"]
        target.write_text("\n".join(lines) + "\n")
        result["path"] = str(target)
    return result
