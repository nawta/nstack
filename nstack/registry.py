import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath

from .paths import repo_root, home as default_home

SIDE_EFFECTS = ("edits_files", "commits", "pushes", "opens_pr", "merges", "deploys", "writes_memory", "writes_memory_conditional", "calls_paid_api")
HOSTS = ("claude", "codex", "cursor")
# The providers whose skills are installed one by one. Each skill has an entry of its own in upstreams.json, with its pin and its folders.
SEPARATE = ("wstack", "kstack")
PROVIDERS = ("gstack", "pstack", "gbrain", "rstack", *SEPARATE, "builtin")
KINDS = ("skill", "playbook", "mode", "check", "builtin")
STATUSES = ("available", "degraded", "unsupported", "planned")
# What a step has to record when it reports on a manuscript, and when it edits one.
MANUSCRIPT_EVIDENCE = {"report": ["review_findings"], "edit": ["modified_files"]}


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
    pins = load("upstreams")
    for name, upstream in pins.items():
        if upstream.get("provider") in SEPARATE:
            _validate_separate_upstream(name, upstream)
    for s in entries:
        for field in ("id", "provider", "kind", "upstream_path", "capabilities", "side_effects", "read_only", "orchestrator", "inputs", "outputs", "permissions", "done_when", "invoke", "status", "notes"):
            if field not in s:
                raise ValueError(f"{s.get('id')}: missing {field}")
        if s["kind"] not in KINDS or s["provider"] not in PROVIDERS:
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
        if s["provider"] in SEPARATE:
            _validate_separate_skill(s, pins)
    for cap, spec in caps.items():
        if not isinstance(spec["exclusive"], bool) or any(x not in ids for x in spec["owners"]):
            raise ValueError(f"Invalid capability: {cap}")
        for owner in map(by_id, spec["owners"]):
            if cap not in owner["capabilities"]:
                raise ValueError(f"{cap}: its owner {owner['id']} does not declare this capability")
        if "manuscript" in spec:
            _validate_manuscript_capability(cap, spec)
    return {"valid": True, "skills": len(entries), "capabilities": len(caps)}


def _relative(path):
    return bool(path) and not PurePosixPath(path).is_absolute() and ".." not in PurePosixPath(path).parts


def _in_skill_folder(path, upstream):
    return _relative(path) and PurePosixPath(path).is_relative_to(PurePosixPath(upstream["skill_path"]).parent)


def _validate_separate_upstream(name, upstream):
    if not re.fullmatch(r"[0-9a-f]{40}", upstream.get("pinned_commit") or ""):
        raise ValueError(f"{name}: needs a 40-character pinned_commit")
    if "license" not in upstream or not upstream.get("repo"):
        raise ValueError(f"{name}: needs a repo and a license; license is null when the repository has none")
    if not _relative(upstream.get("skill_path")) or set(upstream["hosts"]) != set(HOSTS):
        raise ValueError(f"{name}: needs a skill_path and an entry for each of {', '.join(HOSTS)}")
    if not all(_in_skill_folder(path, upstream) for path in upstream.get("mode_files", [])):
        raise ValueError(f"{name}: mode_files must be files of the skill folder")
    for host, settings in upstream["hosts"].items():
        if "locations" not in settings:
            if settings.get("status") != "unsupported" or not settings.get("notes"):
                raise ValueError(f"{name}: {host} needs locations, or status unsupported with a note")
            continue
        if settings.get("status") == "unsupported" or not (settings["locations"] and settings.get("install") and settings.get("invocation")):
            raise ValueError(f"{name}: {host} needs locations, an install command and an invocation")
        # The install command of a Kaggle skill is a git clone, which fails where a copy exists.
        if upstream["provider"] == "kstack" and not settings.get("update"):
            raise ValueError(f"{name}: {host} needs the command that updates a copy")
        for location in settings["locations"]:
            if location.get("scope") not in ("user", "project") or location.get("source") not in ("upstream", "host") or not _relative(location.get("path")):
                raise ValueError(f"{name}: invalid location on {host}")


def _validate_separate_skill(entry, pins):
    upstream = pins.get(entry.get("upstream"), {})
    if upstream.get("provider") != entry["provider"]:
        raise ValueError(f"{entry['id']}: needs a {entry['provider']} upstream")
    if not all(_in_skill_folder(path, upstream) for path in [entry["upstream_path"], *entry.get("needs", [])]):
        raise ValueError(f"{entry['id']}: upstream_path and needs must be files of the skill folder")
    for effect in ("edits_files", "calls_paid_api"):
        if entry["side_effects"][effect] != (effect in entry["permissions"]):
            raise ValueError(f"{entry['id']}: side effects and permissions disagree on {effect}")
    if entry["kind"] == "check" and "runs_bundled_script" not in entry["permissions"]:
        raise ValueError(f"{entry['id']}: a check runs a script of the skill, so its permissions must say runs_bundled_script")
    for host, status in entry["status"].items():
        if status == "degraded" and not upstream["hosts"][host].get("notes"):
            raise ValueError(f"{entry['id']}: degraded on {host} needs a note in {entry['upstream']} that says why")
        supported = "locations" in upstream["hosts"][host]
        if supported != (status != "unsupported") or supported != bool(entry["invoke"][host]):
            raise ValueError(f"{entry['id']}: status or invocation on {host} disagrees with {entry['upstream']}")


def _validate_manuscript_capability(cap, spec):
    """A report capability has owners that cannot edit; an edit capability has owners that say they do."""
    owners = [by_id(x) for x in spec["owners"]]
    if spec["manuscript"] not in MANUSCRIPT_EVIDENCE or not spec.get("done_when"):
        raise ValueError(f"{cap}: manuscript must be report or edit, with done criteria")
    if spec.get("evidence") != MANUSCRIPT_EVIDENCE[spec["manuscript"]]:
        raise ValueError(f"{cap}: a capability with manuscript = {spec['manuscript']} needs the evidence {MANUSCRIPT_EVIDENCE[spec['manuscript']]}")
    if not any(o["provider"] == "builtin" for o in owners):
        raise ValueError(f"{cap}: needs a built-in owner")
    for owner in owners:
        if owner["side_effects"]["edits_files"] != (spec["manuscript"] == "edit") or owner["read_only"] == (spec["manuscript"] == "edit"):
            raise ValueError(f"{cap}: {owner['id']} does not match manuscript = {spec['manuscript']}")


def _plugin_skill(base):
    """Walk only the usual plugin cache depth, without following links."""
    if not base.is_dir():
        return None
    for root, dirs, files in os.walk(base, followlinks=False):
        current = Path(root)
        if len(current.relative_to(base).parts) > 9:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if not (current / d).is_symlink()]
        if current.name == "poteto-mode" and "pstack" in current.parts and "SKILL.md" in files:
            return current / "SKILL.md"
    return None


def detect_availability(home=None, project_dir=None, host="claude"):
    home = Path(home or default_home()).expanduser().resolve()
    project = Path(project_dir).resolve() if project_dir else None
    if host not in HOSTS:
        raise ValueError(f"Unknown host: {host}")
    roots = []
    if host == "claude":
        roots = [home / ".claude/skills/gstack"]
        if project:
            roots.append(project / ".claude/skills/gstack")
    elif host == "codex":
        roots = [home / ".codex/skills/gstack"]
        roots += sorted((home / ".codex/skills").glob("gstack-*"))
        if project:
            roots += [project / ".agents/skills/gstack"] + sorted((project / ".agents/skills").glob("gstack-*"))
    root = next((r for r in roots if (r / "SKILL.md").is_file()), None)
    installed = root is not None
    skills_found = {}
    for item in query(provider="gstack"):
        if item["orchestrator"]:
            continue
        name = item["id"].split(".", 1)[1]
        if host == "claude":
            found = any((r / name / "SKILL.md").is_file() for r in roots)
        elif host == "codex":
            found = (home / ".codex/skills" / f"gstack-{name}" / "SKILL.md").is_file() or bool(project and (project / ".agents/skills" / f"gstack-{name}" / "SKILL.md").is_file())
        else:
            found = False
        skills_found[item["id"]] = found
    commit = None
    version = None
    if root:
        version_file = root / "VERSION"
        if version_file.is_file():
            version = version_file.read_text().strip()
        if (root / ".git").exists():
            try:
                result = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
                if result.returncode == 0:
                    commit = result.stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                pass
    plugin = _plugin_skill(home / (".cursor/plugins" if host == "cursor" else ".claude/plugins")) if host != "codex" else None
    mirror = False
    if host == "codex":
        mirror = any((base / "poteto-mode/SKILL.md").is_file() for base in [home / ".codex/skills", project / ".agents/skills" if project else home / ".agents/skills"])
    paths = {}
    if plugin:
        paths["poteto_mode"] = str(plugin.resolve())
        paths["playbooks_dir"] = str((plugin.parent / "playbooks").resolve())
        for item in query(provider="pstack"):
            if item["kind"] == "playbook":
                playbook = plugin.parent / "playbooks" / Path(item["upstream_path"]).name
                if playbook.is_file(): paths[item["id"]] = str(playbook.resolve())
    from .adapters import gbrain, separate_skills
    health = gbrain.health()
    separate = {}
    for provider in SEPARATE:
        separate[provider], found = separate_skills.detect(provider, home, project, host)
        paths.update(found)
    gstack = {"installed": installed, "root": str(root.resolve()) if root else None, "commit": commit, "version": version, "matches_pin": commit == load("upstreams")["gstack"]["pinned_commit"] if commit else False, "skills": skills_found}
    pstack = {"installed": bool(plugin), "status": "degraded" if host == "codex" else "available" if plugin else "unavailable", "poteto_mode_path": paths.get("poteto_mode"), "playbooks_dir": paths.get("playbooks_dir"), "unofficial_mirror_detected": mirror}
    return {"providers": {"gstack": installed, "pstack": bool(plugin), "gbrain": health["available"], **{provider: found["installed"] for provider, found in separate.items()}, "builtin": True, "rstack": True}, "paths": paths, "gstack": gstack, "pstack": pstack, **separate, "gbrain": health}
