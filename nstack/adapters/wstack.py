"""Find installed writing skills. Everything about a skill comes from registry/, so adding one is a registry edit."""
import importlib.util
import re
import subprocess
from pathlib import Path

from .. import registry


def upstreams():
    return {name: item for name, item in registry.load("upstreams").items() if item.get("provider") == "wstack"}


def _inside(entry, upstream):
    """Path of an entry's file inside the skill folder."""
    return Path(entry["upstream_path"]).relative_to(Path(upstream["skill_path"]).parent)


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
        absent = set()
        for entry in entries:
            if entry["upstream"] != name:
                continue
            target = Path(copies[0]["path"]).parent / _inside(entry, upstream) if copies else None
            skills[entry["id"]] = bool(target and target.is_file())
            if skills[entry["id"]]:
                paths[entry["id"]] = str(target)
            else:
                absent.add(entry["upstream_path"])
        if copies:
            paths[f"skill:{name}"] = call
            found[name].update(invocation=call, missing_files=sorted(absent))
        if absent and found[name]["supported"]:
            found[name].update(install_hint(name, host))
    modules = {entry["python_module"]: importlib.util.find_spec(entry["python_module"]) is not None for entry in entries if entry.get("python_module")}
    return {"installed": any(item["installed"] for item in found.values()), "skills": skills, "upstreams": found, "python_modules": modules}, paths


def missing_file(entry, detail):
    """The file of this entry that an installed copy lacks, or None."""
    files = detail.get("upstreams", {}).get(entry.get("upstream"), {}).get("missing_files", [])
    return entry["upstream_path"] if entry["upstream_path"] in files else None


def revision(copy, upstream):
    """Version and commit of an installed copy, and whether they are the pinned ones. None means that it cannot be told."""
    folder, version, commit = Path(copy["path"]).parent, None, None
    head = Path(copy["path"]).read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]
    match = head.startswith("---") and re.search(r"""^\s*version:\s*["']?(\d[\w.-]*)""", head, re.M)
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


def _spelled(names):
    spelled = "|".join(re.escape(name).replace("_", "[_ -]") for name in sorted(names, key=len, reverse=True))
    return rf"(?<![A-Za-z0-9_-])(?:{spelled})(?![A-Za-z0-9_-])"


def mention(names):
    """A pattern for a request that names one of these skills and does not name it to rule it out."""
    before = "".join(f"(?<!{words} )" for words in ("without", "not use", "n't use", "never use", "not run", "n't run", "not using"))
    after = r"(?!\s*(?:スキル)?\s*[はを]?\s*(?:使わ|使用し(?:ない|ません)|なし|無し|抜き|以外|不要))"
    return before + _spelled(names) + after


def named(entry, request):
    return "upstream" in entry and bool(re.search(mention([entry["upstream"]]), request, re.I))


def ruled_out(entry, request):
    return "upstream" in entry and not named(entry, request) and bool(re.search(_spelled([entry["upstream"]]), request, re.I))


def asked_for(entry, request):
    """False when the upstream runs only on request and this request did not ask."""
    rule = entry.get("only_if_asked")
    return not rule or named(entry, request) or any(re.search(phrase, request, re.I) for phrase in rule["phrases"])
