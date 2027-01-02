"""Transactional skill installation; never edits host settings."""
import json
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, registry
from .adapters.hosts import HOSTS, skill_dir
from .paths import repo_root

MARKER = "<!-- nstack-managed: do not edit; source: "


def _commit():
    result = subprocess.run(["git", "-C", str(repo_root()), "rev-parse", "HEAD"], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def _templates():
    return sorted([*repo_root().glob("skills/*/SKILL.md.tmpl"), *repo_root().glob("rstack/skills/*/SKILL.md.tmpl")])


def _render(source, host):
    body = source.read_text().replace("{{HOST}}", host).replace("{{NSTACK_CLI}}", str((repo_root() / "bin/nstack").resolve())).replace("{{INVOKE_PREFIX}}", HOSTS[host]["invocation_prefix"])
    marker = f"{MARKER}{source.relative_to(repo_root())} -->\n"
    if body.startswith("---\n"):
        end = body.find("\n---\n", 4)
        if end < 0:
            raise ValueError(f"Invalid frontmatter: {source}")
        return body[:end+5] + marker + body[end+5:]
    raise ValueError(f"Missing frontmatter: {source}")


def _managed(path):
    return path.is_file() and MARKER in path.read_text()[:500]


def _hash(path):
    if path.is_symlink():
        return hashlib.sha256(("link:" + os.readlink(path)).encode()).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest_path(home, scope, project_dir):
    return (Path(home) if scope == "user" else Path(project_dir)) / ".nstack/install-manifest.json"


def _mkdir(path, created):
    missing = []
    node = path
    while not node.exists():
        missing.append(node)
        node = node.parent
    for node in reversed(missing):
        node.mkdir()
        created.append(str(node))


def _restore(backups):
    for item in reversed(backups):
        dest, backup = Path(item["path"]), Path(item["backup"])
        if backup.exists() or backup.is_symlink():
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(backup, dest)


def _cleanup_dirs(paths):
    for raw in reversed(paths):
        try:
            Path(raw).rmdir()
        except OSError:
            pass


def install(host, scope, home, project_dir=None, dry_run=False, link_cli=False):
    if sys.version_info < (3, 11):
        raise ValueError("Python 3.11 or later is required")
    if not shutil.which("git"):
        raise ValueError("git is required")
    if host not in ("claude", "codex", "both") or scope not in ("user", "project"):
        raise ValueError("Specify --host claude|codex|both and --scope user|project")
    if scope == "project" and not project_dir:
        raise ValueError("--project-dir is required for project scope")
    if link_cli and scope != "user":
        raise ValueError("--link-cli requires user scope")
    home = Path(home).expanduser().resolve()
    project_dir = Path(project_dir).resolve() if project_dir else None
    manifest_path = _manifest_path(home, scope, project_dir)
    old = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"created": [], "backups": [], "created_dirs": [], "hashes": {}}
    hosts = ("claude", "codex") if host == "both" else (host,)
    targets = []
    for current in hosts:
        for source in _templates():
            name = ("rstack-" if "rstack" in source.parts else "") + source.parent.name
            targets.append((skill_dir(current, scope, home, project_dir) / name / "SKILL.md", _render(source, current), source))
    if link_cli:
        targets.append((home / ".local/bin/nstack", str((repo_root() / "bin/nstack").resolve()), None))
    actions = []
    for dest, content, source in targets:
        if source is None:
            same = dest.is_symlink() and os.readlink(dest) == content
        else:
            same = dest.is_file() and dest.read_text() == content
        if not same:
            actions.append({"path": str(dest), "action": "backup and install" if dest.exists() or dest.is_symlink() else "create"})
    detection = {h: registry.detect_availability(home, project_dir, h) for h in hosts}
    detected = {h: {k: detection[h]["providers"][k] for k in ("gstack", "pstack", *registry.SEPARATE, "gbrain")} for h in hosts}
    versions = {h: {"gstack": detection[h]["gstack"]["version"], "gstack_commit": detection[h]["gstack"]["commit"], "pstack": Path(detection[h]["pstack"]["poteto_mode_path"]).parents[2].name if detection[h]["pstack"]["poteto_mode_path"] else None, "gbrain": detection[h]["gbrain"].get("version")} for h in hosts}
    result = {"changes": len(actions), "actions": actions, "dependencies": {"python": sys.version.split()[0], "git": shutil.which("git"), "upstreams": detected}, "dry_run": dry_run, "protected_backups": []}
    if dry_run or not actions:
        return result
    created = []
    backups = []
    original_backups = list(old.get("original_backups", old.get("backups", [])))
    update_backups = list(old.get("update_backups", []))
    protected_backups = list(old.get("protected_backups", []))
    created_dirs = []
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    try:
        for dest, content, source in targets:
            if str(dest) not in {a["path"] for a in actions}:
                continue
            _mkdir(dest.parent, created_dirs)
            if dest.exists() or dest.is_symlink():
                # Preserve the pre-install version, even if it was managed by another install.
                mirror = str(dest).lstrip("/").replace(":", "_")
                backup = (home / ".nstack/backups" / stamp / mirror)
                _mkdir(backup.parent, created_dirs)
                os.replace(dest, backup)
                entry = {"path": str(dest), "backup": str(backup)}
                backups.append(entry)
                if str(dest) in old["created"]:
                    if old.get("hashes", {}).get(str(dest)) != _hash(backup):
                        protected_backups.append(entry)
                        result["protected_backups"].append(str(backup))
                    else:
                        update_backups.append(entry)
                elif not any(x["path"] == str(dest) for x in original_backups):
                    original_backups.append(entry)
            if source is None:
                dest.symlink_to(content)
            else:
                dest.write_text(content)
            created.append(str(dest))
        _mkdir(manifest_path.parent, created_dirs)
        hashes = dict(old.get("hashes", {}))
        hashes.update({str(dest): _hash(dest) for dest, _, _ in targets if dest.exists() or dest.is_symlink()})
        manifest = {"created": list(dict.fromkeys(old["created"] + created)), "backups": original_backups + update_backups + protected_backups, "original_backups": original_backups, "update_backups": update_backups, "protected_backups": protected_backups, "hashes": hashes, "created_dirs": list(dict.fromkeys(old["created_dirs"] + created_dirs)), "versions": versions, "host": host, "scope": scope, "timestamp": stamp, "nstack_version": __version__, "repo_commit": _commit()}
        temp = manifest_path.with_suffix(".tmp")
        temp.write_text(json.dumps(manifest, indent=2) + "\n")
        os.replace(temp, manifest_path)
    except Exception:
        for raw in reversed(created):
            Path(raw).unlink(missing_ok=True)
        _restore(backups)
        _cleanup_dirs(created_dirs)
        raise
    return result


def uninstall(host, scope, home, project_dir=None, dry_run=False):
    manifest_path = _manifest_path(home, scope, project_dir)
    if not manifest_path.exists():
        return {"changes": 0, "warnings": ["No install manifest"]}
    manifest = json.loads(manifest_path.read_text())
    if manifest["scope"] != scope or host not in ("both", manifest["host"]):
        raise ValueError("Manifest host or scope does not match")
    removable = []
    warnings = []
    for item in manifest.get("protected_backups", []):
        warnings.append(f"Edited backup retained: {item['backup']}")
    for raw in manifest["created"]:
        path = Path(raw)
        if (path.is_file() or path.is_symlink()) and manifest.get("hashes", {}).get(raw) == _hash(path):
            removable.append(raw)
        elif path.exists() or path.is_symlink():
            warnings.append(f"Edited file retained: {raw}")
    result = {"changes": len(removable), "warnings": warnings, "dry_run": dry_run}
    if dry_run:
        return result
    for raw in removable:
        Path(raw).unlink()
    unresolved = []
    for item in reversed(manifest.get("original_backups", manifest["backups"])):
        if not Path(item["path"]).exists() and not Path(item["path"]).is_symlink():
            _restore([item])
        else:
            warnings.append(f"Backup retained: {item['backup']}")
            unresolved.append(item)
    for item in manifest.get("update_backups", []):
        Path(item["backup"]).unlink(missing_ok=True)
    manifest["update_backups"] = []
    if unresolved:
        manifest["original_backups"] = unresolved
        manifest["backups"] = unresolved
        manifest["created"] = [raw for raw in manifest["created"] if raw not in removable]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    else:
        manifest_path.unlink()
    # Remove empty backup directories without touching unrelated files.
    for item in manifest["backups"]:
        node = Path(item["backup"]).parent
        while node != Path(home) and node.exists():
            try: node.rmdir()
            except OSError: break
            node = node.parent
    _cleanup_dirs(manifest["created_dirs"])
    return result


def doctor(home, project_dir=None):
    home = Path(home).expanduser().resolve()
    project_dir = Path(project_dir).resolve() if project_dir else None
    manifests = []
    for scope in ("user", "project"):
        if scope == "project" and not project_dir:
            continue
        path = _manifest_path(home, scope, project_dir)
        if path.exists():
            manifest = json.loads(path.read_text())
            installed = {}
            for host in ("claude", "codex"):
                base = skill_dir(host, scope, home, project_dir)
                installed[host] = [raw for raw in manifest["created"] if Path(raw).parent.parent == base and _managed(Path(raw))]
            manifests.append({"path": str(path), "host": manifest["host"], "scope": scope, "skills": installed, "manifest": manifest})
    providers = {h: registry.detect_availability(home, project_dir, h) for h in ("claude", "codex", "cursor")}
    from .adapters import separate_skills
    pins = registry.load("upstreams")
    for found in providers.values():
        for provider in registry.SEPARATE:
            for name, item in found[provider]["upstreams"].items():
                for copy in item["copies"]:
                    copy.update(separate_skills.revision(copy, pins[name]))
    from . import config
    try:
        cfg = config.load(root=project_dir / ".nstack" if project_dir else None)
        validation = {"valid": True}
    except (ValueError, OSError) as error:
        cfg = None
        validation = {"valid": False, "reason": str(error)}
    degraded = {h: sorted({cap for x in registry.skills() if x["status"][h] in ("degraded", "unsupported", "planned") or (x["provider"] in providers[h]["providers"] and not providers[h]["providers"][x["provider"]]) or (x["provider"] in registry.SEPARATE and (not providers[h][x["provider"]]["skills"][x["id"]] or separate_skills.missing_module(x, providers[h][x["provider"]]))) for cap in x["capabilities"]}) for h in providers}
    return {"python": sys.version.split()[0], "git": shutil.which("git"), "repo_commit": _commit(), "installed_nstack_skills": manifests, "providers": providers, "gbrain": providers["claude"]["gbrain"], "memory_project_isolation": cfg["memory"]["project_isolation"] if cfg else None, "profile": cfg["profile"] if cfg else None, "config_validation": validation, "degraded_capabilities": degraded}
