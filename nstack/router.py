import tomllib
import subprocess
from pathlib import Path

from . import config, registry, policy
from .classify import classify
from .paths import repo_root

GUARD = "Run only the named playbook. Do not invoke /nstack, /gstack, /autoplan, or poteto-mode routing to other playbooks inside this step."

NOT_INSTALLED = "not installed"


def _condition(expr, classification, cfg):
    if not expr:
        return True
    if expr == "independent_review":
        setting = cfg["verification"]["independent_review"]
        return setting == "always" or (setting == "adaptive" and (classification["risk"] == "high" or classification["size"] == "large"))
    if expr == "memory_enabled":
        return cfg["memory"]["enabled"]
    if expr == "risk>=high":
        return classification["risk"] == "high"
    if expr.startswith("not "):
        return not classification["flags"].get(expr[4:], False)
    if expr in classification["flags"]:
        return classification["flags"][expr]
    raise ValueError(f"Unknown workflow condition: {expr}")


def build_plan(request, profile=None, availability=None, host="claude", overrides=None):
    overrides = overrides or {}
    if host not in registry.HOSTS:
        raise ValueError(f"Unknown host: {host}")
    cfg = config.load(profile, overrides.get("state_root"))
    classification = classify(request, overrides.get("type"))
    workflow = tomllib.loads((repo_root() / f"workflows/{classification['task_type']}.toml").read_text())
    if availability is None:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        project_dir = Path(top.stdout.strip()) if top.returncode == 0 else Path.cwd()
        availability = registry.detect_availability(project_dir=project_dir, host=host)
    providers = availability.get("providers", availability)
    details = availability if "providers" in availability else {}
    paths = details.get("paths", {})
    def problem(skill):
        """Why this entry cannot own a step on this host, or None when it can."""
        provider = skill["provider"]
        if skill["orchestrator"]:
            return "orchestrators never own a step"
        if skill["status"][host] not in ("available", "degraded"):
            return f"{skill['status'][host]} on {host}"
        if provider != "builtin" and not cfg["providers"][provider]["enabled"]:
            return f"providers.{provider} is turned off"
        if not providers.get(provider, provider in ("builtin", "rstack")):
            return NOT_INSTALLED
        if details.get(provider, {}).get("skills", {}).get(skill["id"]) is False:
            return NOT_INSTALLED
        if provider == "pstack" and skill["kind"] == "playbook" and not (paths.get(skill["id"]) and Path(paths[skill["id"]]).is_file()):
            return NOT_INSTALLED
        return None
    steps, skipped, warnings = [], [], []
    for raw in workflow["steps"]:
        owner_id = raw.get("owner")
        if owner_id and registry.by_id(owner_id) is None:
            raise ValueError(f"Unknown workflow owner: {owner_id}")
        if owner_id and registry.by_id(owner_id)["orchestrator"]:
            raise ValueError(f"Orchestrator cannot own a step: {owner_id}")
        reason = ""
        if not _condition(raw.get("when"), classification, cfg):
            reason = f"Condition false: {raw['when']}"
        if raw["capability"] in ("memory_read", "memory_write") and (not cfg["memory"]["enabled"] or not providers.get("gbrain", False)):
            reason = "gbrain unavailable (optional)"
        candidates = [owner_id] if owner_id else []
        candidates += raw.get("fallback", [])
        candidates += registry.capabilities()[raw["capability"]]["owners"]
        candidates += [s["id"] for s in registry.query(raw["capability"], "builtin")]
        seen = set(); candidates = [x for x in candidates if x and not (x in seen or seen.add(x))]
        chosen = next((registry.by_id(x) for x in candidates if registry.by_id(x) and not problem(registry.by_id(x))), None)
        original = registry.by_id(owner_id) if owner_id else None
        planned = bool(original and original["status"][host] == "planned")
        if not chosen:
            reason = reason or "No available owner"
        status = "skipped" if reason and reason != "No available owner" else "blocked" if not chosen else "degraded" if (planned or chosen["id"] != owner_id or chosen["status"][host] == "degraded") else "available"
        if planned and chosen:
            warnings.append(f"{raw['id']}: planned skill replaced by {chosen['id']}; result requires manual verification")
        owner = original if status == "skipped" and original else chosen or original
        from .adapters.hosts import render_invoke
        invoke = render_invoke(owner, host, paths) if owner else None
        brief = raw["brief"]
        if host == "codex" and original and original["provider"] == "pstack" and chosen and chosen["provider"] == "builtin":
            brief += " Do this step directly. Original playbook done criteria: " + "; ".join(original["done_when"])
        if owner and owner["provider"] == "pstack":
            brief += " " + GUARD + " Stop before " + ", ".join(raw.get("stop_before", [])) + " unless approved."
        if owner and owner["side_effects"].get("writes_memory_conditional"):
            brief += " If this skill offers to save to GBrain, decline; record candidates with nstack memory propose instead."
            warnings.append(f"{raw['id']}: {owner['id']} may write GBrain conditionally; use nstack memory propose")
        if raw["capability"] == "independent_review":
            impl = next((s for s in steps if s["capability"] in ("implementation", "debugging", "refactoring", "optimization", "autonomous_control")), None)
            if impl and owner and impl["provider"] == owner["provider"]:
                status = "skipped"; reason = "Reviewer is not independent of implementation provider"
            brief += " Report-only; do not edit files."
        stop = list(raw.get("stop_before", []))
        if raw["id"] in ("open_pr", "release") and owner and owner["side_effects"]["commits"]:
            stop.append("commit")
        step = {"id":raw["id"],"capability":raw["capability"],"owner":owner["id"] if owner else None,"provider":owner["provider"] if owner else None,"kind":owner["kind"] if owner else None,"status":status,"invoke":invoke,"brief":brief,"stop_before":stop,"gates":raw.get("gates",[]),"done_when":raw["done_when"],"requires":raw.get("requires",[]),"fallback_used":bool(chosen and chosen["id"] != owner_id),"reason":reason}
        steps.append(step)
        if status == "skipped":
            skipped.append({"id":raw["id"],"reason":reason})
    plan = {"task_type":classification["task_type"],"classification":classification,"profile":cfg["profile"],"host":host,"steps":steps,"skipped_steps":skipped,"warnings":warnings}
    conflicts = policy.check_conflicts(plan)
    if conflicts:
        plan["warnings"].append({"policy_conflicts":conflicts})
    return plan
