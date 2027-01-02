"""Find the separately installed skills of a provider. Everything about a skill comes from registry/, so adding one is a registry edit."""
import importlib.util
import re
import subprocess
from pathlib import Path

from .. import registry
from ..text import visible


def upstreams(provider):
    return {name: item for name, item in registry.load("upstreams").items() if item.get("provider") == provider}


def _inside(path, upstream):
    return Path(path).relative_to(Path(upstream["skill_path"]).parent)


def _called(name, upstream):
    """The name in the SKILL.md. It is the name of the skill's folder, or of the upstream when the skill is the whole repository."""
    return Path(upstream["skill_path"]).parent.name or name


def _identity(name, upstream):
    """How a list of missing files names the SKILL.md of this skill when the folder holds another one or a part of it."""
    return f"complete {upstream['skill_path']} that is named {_called(name, upstream)}"


def needed(entry, upstream):
    """What an installed copy must hold before this entry can run, by the path of each file in the upstream."""
    shared = upstream.get("mode_files", []) if entry["kind"] == "mode" else []
    return [_identity(entry["upstream"], upstream), entry["upstream_path"], *entry.get("needs", []), *shared]


def _head(skill_file):
    """The front matter of a SKILL.md, or an empty string when it has no end or when no instructions follow it."""
    try:
        text = skill_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    first, *lines = [line.rstrip(" \t") for line in text.split("\n")]
    # The first closing line ends the front matter, also when nothing stands before it.
    end = lines.index("---") if first == "---" and "---" in lines else None
    return "\n".join(lines[:end]) if end is not None and visible("".join(lines[end + 1:])) else ""


def _named(head):
    """The value of the one `name` of a front matter, or None when it has none or more than one."""
    names = re.findall(r"""^["']?name["']?[ \t]*:(.*)$""", head, re.M)
    return re.sub(r"""^(["'])(.*)\1$""", r"\2", names[0].strip()) if len(names) == 1 else None


def _holds(folder, file, name, upstream):
    if file == _identity(name, upstream):
        return _named(_head(folder / "SKILL.md")) == _called(name, upstream)
    return (folder / _inside(file, upstream)).is_file()


def _folder(base, pattern):
    """The folder a location names. A `*` stands for a plugin version, and the newest one wins."""
    if "*" not in pattern:
        return base / pattern
    depth = Path(pattern).parts.index("*")
    versions = [path for path in base.glob(pattern) if (path / "SKILL.md").is_file()]
    return max(versions, key=lambda path: [int(n) for n in re.findall(r"\d+", path.relative_to(base).parts[depth])], default=base / pattern)


def _find(settings, home, project):
    """Installed copies in the order the host prefers them, and how the host calls the first one."""
    copies, calls = [], []
    for location in settings.get("locations", []):
        base = home if location["scope"] == "user" else project
        folder = _folder(base, location["path"]) if base else None
        if folder and (folder / "SKILL.md").is_file():
            copies.append({"scope": location["scope"], "path": str(folder / "SKILL.md")})
            calls.append(location.get("invocation", settings["invocation"]))
    return copies, calls[0] if calls else None


def detect(provider, home, project, host):
    """Return the part of an availability record for this provider and the paths its invocations need."""
    found, skills, paths = {}, {}, {}
    entries = registry.query(provider=provider)
    for name, upstream in upstreams(provider).items():
        settings = upstream["hosts"][host]
        copies, call = _find(settings, home, project)
        folder = Path(copies[0]["path"]).parent if copies else None
        files = {entry["id"]: needed(entry, upstream) for entry in entries if entry["upstream"] == name}
        absent = {file for file in set().union(*files.values()) if not folder or not _holds(folder, file, name, upstream)}
        found[name] = {"supported": "locations" in settings, "installed": bool(copies) and _identity(name, upstream) not in absent, "copies": copies}
        for entry in entries:
            if entry["id"] not in files:
                continue
            skills[entry["id"]] = absent.isdisjoint(files[entry["id"]])
            if skills[entry["id"]]:
                paths[entry["id"]] = str(folder / _inside(entry["upstream_path"], upstream))
        if copies:
            paths[f"skill:{name}"] = call
            found[name].update(invocation=call, missing_files=sorted(absent))
        if absent and found[name]["supported"]:
            found[name].update(install_hint(name, host, {"upstreams": found}))
    modules = {entry["python_module"]: importlib.util.find_spec(entry["python_module"]) is not None for entry in entries if entry.get("python_module")}
    return {"installed": any(item["installed"] for item in found.values()), "skills": skills, "upstreams": found, "python_modules": modules}, paths


def missing_file(entry, detail):
    absent = detail.get("upstreams", {}).get(entry["upstream"], {}).get("missing_files", [])
    return next((file for file in needed(entry, registry.load("upstreams")[entry["upstream"]]) if file in absent), None)


def missing_module(entry, detail):
    """The Python module that this entry needs and detection could not import, or None."""
    module = entry.get("python_module")
    return module if detail.get("python_modules", {}).get(module) is False else None


def revision(copy, upstream):
    """Version and commit of an installed copy, and whether they are the pinned ones. None means that it cannot be told."""
    folder, version, commit = Path(copy["path"]).parent, None, None
    match = re.search(r"""^\s*version:\s*["']?(\d[\w.-]*)""", _head(Path(copy["path"])), re.M)
    if match:
        version = match[1]
    try:
        # A commit counts only where the folder sits in its own repository, so that a copy
        # inside the user's project is not taken for a checkout of the upstream.
        git = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-prefix", "HEAD"], capture_output=True, text=True, timeout=5)
        prefix, _, rest = git.stdout.partition("\n")
        if git.returncode == 0 and Path(prefix) == Path(upstream["skill_path"]).parent:
            commit = rest.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    matches = commit == upstream["pinned_commit"] if commit else version == upstream["version"] if version and "version" in upstream else None
    return {"version": version, "commit": commit, "matches_pin": matches}


def install_hint(name, host, detail=None):
    """How to install the skill on this host, in the words of its upstream, or how to update an installed copy that lacks files, and which ones it lacks."""
    upstream = registry.load("upstreams")[name]
    settings = upstream["hosts"][host]
    files = (detail or {}).get("upstreams", {}).get(name, {}).get("missing_files")
    commands = ("update",) if files and "update" in settings else ("install", "install_project")
    return {**({"missing_files": files} if files else {}), "repo": upstream["repo"], **{key: settings[key] for key in commands if key in settings}}
