import tomllib

from . import registry
from .paths import repo_root

ACTIONS = ("push", "merge", "deploy", "destructive_delete", "paid_api", "memory_write", "budget_increase", "final_test_set", "open_pr")
# Only the user can approve these, and a step that has one of them as a gate waits for it.
USER_ONLY = ("paid_api",)
EFFECT_CAPS = {"commits": "commit", "opens_pr": "open_pr", "pushes": "push", "merges": "merge", "deploys": "deploy", "writes_memory": "memory_write"}


class PolicyConflict(ValueError):
    pass


class ApprovalRequired(ValueError):
    pass


def check_conflicts(plan):
    caps = registry.capabilities()
    owners = {cap: set() for cap, value in caps.items() if value["exclusive"]}
    for step in plan["steps"]:
        if step["status"] in ("skipped", "blocked"):
            continue
        owner = step["owner"]
        skill = registry.by_id(owner)
        if not skill:
            continue
        if step["capability"] in owners:
            owners[step["capability"]].add(owner)
        for effect, cap in EFFECT_CAPS.items():
            if skill["side_effects"][effect] and cap not in step.get("stop_before", []):
                owners[cap].add(owner)
    return [{"capability": cap, "owners": sorted(ids)} for cap, ids in owners.items() if len(ids) > 1]


def check_proposal(old_cfg, new_cfg):
    rules = tomllib.loads((repo_root() / "config/protected.toml").read_text())["keys"]
    violations = []
    def get(data, path):
        for part in path.split("."):
            data = data[part]
        return data
    for key, direction in rules.items():
        keys = [key] if not key.endswith(".*") else [key[:-1] + item for item in old_cfg[key[:-2]]]
        for path in keys:
            old, new = get(old_cfg, path), get(new_cfg, path)
            bad = (direction == "false_or_unchanged" and new and not old) or (direction == "true_or_unchanged" and old and not new) or (direction == "explicit" and new != "explicit") or (direction == "no_increase" and new > old)
            if bad:
                violations.append({"key": path, "old": old, "new": new})
    return violations


def check_lineage(parent, step, active_children):
    if parent["orchestrator_depth"] + 1 > 1:
        raise PolicyConflict("Nested orchestration depth exceeds 1")
    if step not in parent["step_status"]:
        raise PolicyConflict(f"Unknown parent step: {step}")
    child = next((child for child in active_children if child["parent_task"] == parent["task_id"] and child["parent_step"] == step and child["status"] in ("active", "blocked")), None)
    if child:
        raise PolicyConflict(f"Parent step already has an active or blocked child: {step}; run nstack close {child['task_id']} --reason R if it is stale")


def gate_check(state, step):
    selected = next((s for s in state["selected_skills"] if s["id"] == step), None)
    if not selected:
        raise ValueError(f"Unknown step: {step}")
    return [action for action in selected["gates"] if not approved(state, action)]


def approved(state, action):
    given = state["approvals"].get(action)
    if action in USER_ONLY:
        return isinstance(given, dict) and given.get("by") == "user"
    return action in state["approvals"]


def require_user(state, step):
    """Refuse to start or close a step before the user approves it. --force and --unverified do not lift this."""
    missing = [action for action in step.get("gates", []) if action in USER_ONLY and not approved(state, action)]
    if missing:
        raise ApprovalRequired(f"Step {step['id']} needs the user's approval for {', '.join(missing)}. {ask_user(state['task_id'], missing[0])}")


def ask_user(task_id, action):
    return f"Ask the user. Only after an explicit yes, run: nstack approve {task_id} {action} --by user"
