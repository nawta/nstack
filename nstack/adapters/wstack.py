"""Find installed writing skills. Everything about a skill comes from registry/, so adding one is a registry edit."""
import importlib.util
import re
import subprocess
from pathlib import Path

from .. import registry


def upstreams():
    return {name: item for name, item in registry.load("upstreams").items() if item.get("provider") == "wstack"}


def _inside(path, upstream):
    return Path(path).relative_to(Path(upstream["skill_path"]).parent)


def _identity(name, upstream):
    """How a list of missing files names the SKILL.md of this skill when the folder holds another one."""
    return f"{upstream['skill_path']} that is named {name}"


def needed(entry, upstream):
    """What an installed copy must hold before this entry can run, by the path of each file in the upstream."""
    shared = upstream.get("mode_files", []) if entry["kind"] == "mode" else []
    return [_identity(entry["upstream"], upstream), entry["upstream_path"], *entry.get("needs", []), *shared]


def _head(skill_file):
    """The frontmatter of a SKILL.md, or an empty string when there is none to read."""
    try:
        text = skill_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text.split("\n---", 1)[0] if text.startswith("---") else ""


def _holds(folder, file, name, upstream):
    if file == _identity(name, upstream):
        return bool(re.search(rf"""^name:\s*(["']?){re.escape(name)}\1\s*$""", _head(folder / "SKILL.md"), re.M))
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


def detect(home, project, host):
    """Return the wstack part of an availability record and the paths its invocations need."""
    found, skills, paths = {}, {}, {}
    entries = registry.query(provider="wstack")
    for name, upstream in upstreams().items():
        settings = upstream["hosts"][host]
        copies, call = _find(settings, home, project)
        found[name] = {"supported": "locations" in settings, "installed": bool(copies), "copies": copies}
        folder = Path(copies[0]["path"]).parent if copies else None
        files = {entry["id"]: needed(entry, upstream) for entry in entries if entry["upstream"] == name}
        absent = {file for file in set().union(*files.values()) if not folder or not _holds(folder, file, name, upstream)}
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
            found[name].update(install_hint(name, host))
    modules = {entry["python_module"]: importlib.util.find_spec(entry["python_module"]) is not None for entry in entries if entry.get("python_module")}
    return {"installed": any(item["installed"] for item in found.values()), "skills": skills, "upstreams": found, "python_modules": modules}, paths


def missing_file(entry, detail):
    absent = detail.get("upstreams", {}).get(entry["upstream"], {}).get("missing_files", [])
    return next((file for file in needed(entry, upstreams()[entry["upstream"]]) if file in absent), None)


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
    """How the upstream itself says to install the skill on this host, and what an installed copy lacks."""
    upstream = upstreams()[name]
    settings = upstream["hosts"][host]
    files = (detail or {}).get("upstreams", {}).get(name, {}).get("missing_files")
    return {**({"missing_files": files} if files else {}), "repo": upstream["repo"], **{key: settings[key] for key in ("install", "install_project") if key in settings}}


def spelled(names):
    """A pattern that finds one of these names where it stands alone."""
    names = "|".join(re.escape(name).replace("_", "[_ -]") for name in sorted(names, key=len, reverse=True))
    return rf"(?<![A-Za-z0-9_-])(?:{names})(?![A-Za-z0-9_-])"


def refused(entry, forbids):
    """True when the request rules out this skill by name, or every skill."""
    return "upstream" in entry and (forbids["skills"] == "all" or entry["upstream"] in forbids["skills"])


def asked_for(entry, reading):
    """False when the upstream runs only on request and this request neither names it nor asks for polishing with a skill."""
    return not entry.get("only_if_asked") or entry["upstream"] in reading["names"] or reading["polish_with_skill"]
