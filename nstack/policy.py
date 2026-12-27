import tomllib

from . import reading, registry
from .paths import repo_root
from .text import fingerprint

ACTIONS = ("push", "merge", "deploy", "destructive_delete", "paid_api", "memory_write", "budget_increase", "final_test_set", "open_pr")
# Only the user can approve these, and a step that has one of them as a gate waits for it.
USER_ONLY = ("paid_api",)
ONE_YES = "A yes is for one attempt, so one for an earlier attempt does not count"
# The capability of the step that sends a paper to other models. Only a reading that names a reviewer in `panel` puts it into a plan.
PANEL = "blind_panel"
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


def check_stamp(plan, request):
    """Refuse to save a writing plan that another version built, or that was changed after `router.build_plan` had rendered its steps."""
    if plan["task_type"] not in reading.FIELDS and not plan.get("reading"):
        return
    stamp = plan.get("stamp") or {}
    if stamp.get("rules") != reading.RULES:
        raise PolicyConflict(f"This plan was built by other rules for writing plans than the ones of this version, number {reading.RULES}, so it is not saved. Plan the request again")
    if stamp != reading.stamp(plan, request):
        raise PolicyConflict("This plan was changed after it was built, or it was built for another request, so its steps may not say what its reading says. It is not saved. Plan the request again")


def check_child(plan, parent, step):
    """Refuse a child that could do more than its parent and the step that it works for allow, however its plan was made.

    An engineering parent allows a writing child every edit in a step that is not read-only. An engineering child of an engineering parent is not checked.
    Only a child of a panel step may send a paper to other models, whatever the parent is.
    """
    writing = parent.get("reading")
    if writing and not plan.get("reading"):
        raise PolicyConflict(f"A {plan['task_type']} plan cannot keep to the limits of a writing task, so its child needs a writing type and a reading")
    above = next(s for s in parent["selected_skills"] if s["id"] == step)
    edits = [child for child in plan["steps"] if "edits_files" in child.get("side_effects", [])]
    for child in edits:
        if not _allows(parent, above, plan, child):
            raise PolicyConflict(f"Step {child['id']} of the child would edit files, and step {step} of its parent does not allow this edit")
    panel = next((child for child in plan["steps"] if child["capability"] == PANEL and child["status"] != "skipped"), None)
    if writing and (edits or panel) and fingerprint(plan["reading"]["target"]) != parent["target_id"]:
        raise PolicyConflict(f"A child that edits, or that sends the paper to other models, works on the target of its parent, because NStack cannot tell whether another target lies inside it. Give \"target\": \"{writing['target']}\", character for character, and name the part in the request of the child")
    if writing and (more := [*reading.beyond(plan["task_type"], plan["reading"], parent, above)]):
        raise PolicyConflict(" ".join([*more, f"If the user asked for this work, plan the request of the parent again with --supersedes {parent['task_id']}"]))
    if panel and above["capability"] != PANEL:
        raise PolicyConflict(f"Step {panel['id']} of the child would send the paper to other models, and step {step} of its parent does not. Give \"panel\": [] in the reading of the child, or plan the panel as a task without a parent")
    if not writing:
        return
    quoted = [f'"{text}"' for texts in reading.restrictions(parent) for text in texts]
    ruled_out = [sentence for name, sentence in reading.RULED_OUT.items() if reading.refuses(parent, name)]
    for child in plan["steps"]:
        upstream = (registry.by_id(child["owner"]) or {}).get("upstream")
        if child["status"] != "skipped" and (not all(text in child["brief"] for text in quoted) or not all(text in child["invoke"] for text in ruled_out) or upstream and reading.refuses(parent, upstream)):
            raise PolicyConflict(f"Step {child['id']} does not keep the limits and the refused skills of its parent. Build the plan with this parent, as nstack plan --child-of does")


def may_change_files(step):
    """Whether the text can be another one after a step, so that a yes from before it does not count any more.

    A step of a writing plan says whether it edits files. Any other step may, unless the registry knows its owner as read-only.
    `_allows` and `state._may_edit` answer other questions: what a child may edit, and which edits NStack refuses.
    """
    if "side_effects" in step:
        return "edits_files" in step["side_effects"]
    owner = registry.by_id(step.get("owner"))
    return not (owner and owner["read_only"])


def _allows(parent, above, plan, child):
    """Whether a parent step may itself make the edit of this writing step."""
    if "side_effects" in above:
        kinds = (above["capability"], *reading.COVERS_TOO.get(above["capability"], ()))
        return child["capability"] in kinds and plan["reading"][child["grant"]] in reading.COVERS[child["grant"]][parent["reading"][above["grant"]]]
    owner = registry.by_id(above.get("owner"))
    return bool(owner and not owner["read_only"])


def paid(capability, owner):
    """Whether a step can hand text to another model. The step of a panel can whoever owns it, because the built-in agent may find the script too."""
    return capability == PANEL or bool(owner and owner["side_effects"]["calls_paid_api"])


def gates(step):
    """The approvals that a step waits for. A saved step cannot leave out the one for text that goes to another model, because the capability and the registry say so."""
    sends = paid(step.get("capability"), registry.by_id(step.get("owner")))
    return list(dict.fromkeys([*step.get("gates", []), *(["paid_api"] if sends else [])]))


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
    return ApprovalRequired(f"Step {step} waits for the user's approval of {', '.join(missing)}. Ask the user. Only after an explicit yes, run {approve}, and then {check}. After a no, plan the request again with --supersedes {task}, or run {reopen} and go on without this step" + (f". {ONE_YES}" if set(missing) & set(USER_ONLY) else ""))


def approved(state, action):
    given = state["approvals"].get(action)
    if action in USER_ONLY:
        return isinstance(given, dict) and given.get("by") == "user"
    return action in state["approvals"]


def needs_yes(step):
    """Whether a step waits for an approval that only the user gives."""
    return any(action in USER_ONLY for action in gates(step))


def takes_yes(state):
    """Whether the plan of a task has a step that waits for such an approval. Without one, as in every engineering task, the approval is no yes to a text."""
    return any(needs_yes(step) for step in state["selected_skills"])


def end_yes(state, data):
    """Take the approvals that only the user gives off a task. The history keeps them in the data of the event that ends them."""
    if ended := {action: state["approvals"].pop(action) for action in USER_ONLY if action in state["approvals"]}:
        data["ended_approvals"] = ended


def require_user(state, step):
    """Refuse to start or close a step before the user approves it. --force and --unverified do not lift this."""
    missing = [action for action in gates(step) if action in USER_ONLY and not approved(state, action)]
    if missing:
        raise ApprovalRequired(f"Step {step['id']} needs the user's approval for {', '.join(missing)}. {ask_user(state['task_id'], missing[0])}")


def ask_user(task_id, *actions):
    return "Ask the user. Only after an explicit yes, run: " + ", ".join(f"nstack approve {task_id} {action} --by user" for action in actions) + (f". {ONE_YES}" if set(actions) & set(USER_ONLY) else "")
