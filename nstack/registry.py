import json

from .paths import repo_root

SIDE_EFFECTS = ("edits_files", "commits", "pushes", "opens_pr", "merges", "deploys", "writes_memory", "calls_paid_api")
HOSTS = ("claude", "codex", "cursor")
STATUSES = ("available", "degraded", "unsupported", "planned")


def load(name):
    return json.loads((repo_root() / f"registry/{name}.json").read_text())


def skills():
    return load("skills")


def capabilities():
    return load("capabilities")


def by_id(skill_id):
    return next((s for s in skills() if s["id"] == skill_id), None)


def query(capability=None, provider=None):
    return [s for s in skills() if (capability is None or capability in s["capabilities"]) and (provider is None or s["provider"] == provider)]


def validate():
    entries = skills()
    ids = [s["id"] for s in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate skill id")
    caps = capabilities()
    for s in entries:
        for field in ("id", "provider", "kind", "upstream_path", "capabilities", "side_effects", "read_only", "orchestrator", "inputs", "outputs", "permissions", "done_when", "invoke", "status", "notes"):
            if field not in s:
                raise ValueError(f"{s.get('id')}: missing {field}")
        if s["kind"] not in ("skill", "playbook", "builtin") or s["provider"] not in ("gstack", "pstack", "gbrain", "rstack", "builtin"):
            raise ValueError(f"{s['id']}: invalid kind/provider")
        if set(s["side_effects"]) != set(SIDE_EFFECTS) or not all(isinstance(v, bool) for v in s["side_effects"].values()):
            raise ValueError(f"{s['id']}: invalid side effects")
        if set(s["status"]) != set(HOSTS) or not set(s["status"].values()) <= set(STATUSES):
            raise ValueError(f"{s['id']}: invalid status")
        if set(s["invoke"]) != set(HOSTS):
            raise ValueError(f"{s['id']}: invalid invoke")
        for cap in s["capabilities"]:
            if cap not in caps:
                raise ValueError(f"{s['id']}: unknown capability {cap}")
    for cap, spec in caps.items():
        if not isinstance(spec["exclusive"], bool) or any(x not in ids for x in spec["owners"]):
            raise ValueError(f"Invalid capability: {cap}")
    return {"valid": True, "skills": len(entries), "capabilities": len(caps)}


def detect_availability(home=None):
    # TODO: run 2 implements real upstream detection.
    return {"providers": {"gstack": False, "pstack": False, "gbrain": False, "builtin": True, "rstack": True}, "paths": {}}
