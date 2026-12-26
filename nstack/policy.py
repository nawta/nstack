import tomllib

from . import registry
from .paths import repo_root
from .text import fingerprint

ACTIONS = ("push", "merge", "deploy", "destructive_delete", "paid_api", "memory_write", "budget_increase", "final_test_set", "open_pr")
# Only the user can approve these, and a step that has one of them as a gate waits for it.
USER_ONLY = ("paid_api",)
# The statuses of a step that has no work left.
OVER = ("done", "skipped")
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
    if parent["step_status"][step] not in ("pending", "failed", "running"):
        raise PolicyConflict(f"Step {step} of the parent task is {parent['step_status'][step]}, so no child can work for it")
    child = next((child for child in active_children if child["parent_task"] == parent["task_id"] and child["parent_step"] == step and child["status"] in ("active", "blocked")), None)
    if child:
        raise PolicyConflict(f"Parent step already has an active or blocked child: {step}; run nstack close {child['task_id']} --reason R if it is stale")


def check_child(plan, parent, step):
    """Refuse a writing child that edits more than the step of its parent may edit, one that edits another target than its writing parent, and an engineering child of a writing parent. An engineering child of an engineering parent is not checked. The limits and the refused skills of the parent are in the plan already."""
    if parent.get("reading") and not plan.get("reading"):
        raise PolicyConflict(f"A {plan['task_type']} plan cannot keep to the limits of a writing task, so its child needs a writing type and a reading")
    above = next(s for s in parent["selected_skills"] if s["id"] == step)
    edits = [child for child in plan["steps"] if "edits_files" in child.get("side_effects", [])]
    for child in edits:
        if not _allows(above, child):
            raise PolicyConflict(f"Step {child['id']} of the child would edit files, and step {step} of its parent does not allow this edit")
    if edits and parent.get("reading") and fingerprint(plan["reading"]["target"]) != parent.get("target_id"):
        raise PolicyConflict(f"A child that edits works on the target of its parent, because NStack cannot tell whether another target lies inside it. Give \"target\": \"{parent['reading']['target']}\" and name the part in the request of the child")


def _allows(above, child):
    """Whether a parent step may itself make the edit of this writing step."""
    if "side_effects" in above:
        return above["capability"] == child["capability"] and above["grant"] in ("rebuild", child["grant"])
    owner = registry.by_id(above.get("owner"))
    return bool(owner and not owner["read_only"])


def gates(step):
    """The approvals that a step waits for. A saved step cannot leave out the one for a paid owner, because the registry says who that is."""
    owner = registry.by_id(step.get("owner"))
    paid = owner and owner["side_effects"]["calls_paid_api"]
    return list(dict.fromkeys([*step.get("gates", []), *(["paid_api"] if paid else [])]))


def gate_check(state, step):
    selected = next((s for s in state["selected_skills"] if s["id"] == step), None)
    if not selected:
        raise ValueError(f"Unknown step: {step}")
    return [action for action in gates(selected) if not approved(state, action)]


def check_live(state, step):
    if (status := state["step_status"].get(step)) in OVER:
        raise PolicyConflict(f"Step {step} is {status}, so it has no work left")


def stopped(state):
    """The error for work on a task that is blocked or closed, with the way on."""
    task, block = state["task_id"], state.get("block_reason") or {}
    reopen = f"nstack reopen {task} --reason R"
    if state["status"] == "closed":
        return ValueError(f"Task {task} is closed. To go on, run {reopen}")
    # An earlier version let a step that is over block the task at its gate.
    if block.get("kind") != "gate" or state["step_status"].get(block["step"]) in OVER:
        return ValueError(f"Task {task} is blocked by {block.get('kind', 'an unknown cause')}. To go on, run {reopen}")
    step, check = block["step"], f"nstack gate check {task} {block['step']}"
    missing = gate_check(state, step)
    if not missing:
        return ApprovalRequired(f"The approval for step {step} is recorded. To go on, run {check}")
    approve = ", ".join(f"nstack approve {task} {action} --by user" for action in missing)
    return ApprovalRequired(f"Step {step} waits for the user's approval of {', '.join(missing)}. Ask the user. Only after an explicit yes, run {approve}, and then {check}. After a no, plan the request again with --supersedes {task}, or run {reopen} and go on without this step")


def approved(state, action):
    given = state["approvals"].get(action)
    if action in USER_ONLY:
        return isinstance(given, dict) and given.get("by") == "user"
    return action in state["approvals"]


def require_user(state, step):
    """Refuse to start or close a step before the user approves it. --force and --unverified do not lift this."""
    missing = [action for action in gates(step) if action in USER_ONLY and not approved(state, action)]
    if missing:
        raise ApprovalRequired(f"Step {step['id']} needs the user's approval for {', '.join(missing)}. {ask_user(state['task_id'], missing[0])}")


def ask_user(task_id, *actions):
    return "Ask the user. Only after an explicit yes, run: " + ", ".join(f"nstack approve {task_id} {action} --by user" for action in actions)
