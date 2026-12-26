"""Find installed writing skills. Everything about a skill comes from registry/, so adding one is a registry edit."""
import importlib.util
import re
from pathlib import Path

from .. import registry
from .hosts import HOSTS


def upstreams():
    return {name: item for name, item in registry.load("upstreams").items() if item.get("provider") == "wstack"}


def supported(upstream, host):
    return upstream["hosts"].get(host, {}).get("status") != "unsupported"


def _plugin_files(upstream, host, home):
    plugin, _, marketplace = upstream["hosts"].get(host, {}).get("plugin", "").partition("@")
    cache = HOSTS[host]["plugin_cache"]
    if not plugin or not cache:
        return []
    found = (home / cache / marketplace / plugin).glob(f"*/{upstream['skill_path']}")
    return sorted(found, key=lambda path: [int(n) for n in re.findall(r"\d+", path.relative_to(home / cache).parts[2])])[-1:]


def _find(name, upstream, host, home, project):
    """Installed copies in the order the host prefers them."""
    places = [("user", home / folder / name / "SKILL.md") for folder in HOSTS[host]["skill_search"]["user"]]
    if project:
        places += [("project", project / folder / name / "SKILL.md") for folder in HOSTS[host]["skill_search"]["project"]]
    places += [("plugin", path) for path in _plugin_files(upstream, host, home)]
    return [{"scope": scope, "path": str(path)} for scope, path in places if path.is_file()]


def detect(home, project, host):
    """Return the wstack part of an availability record and the paths its invocations need."""
    prefix = HOSTS[host]["invocation_prefix"]
    found, skills, paths = {}, {}, {}
    for name, upstream in upstreams().items():
        copies = _find(name, upstream, host, home, project) if supported(upstream, host) else []
        found[name] = {"supported": supported(upstream, host), "installed": bool(copies), "copies": copies}
        if copies:
            plugin = upstream["hosts"][host].get("plugin", "").partition("@")[0]
            call = f"{plugin}:{name}" if copies[0]["scope"] == "plugin" else name
            found[name]["invocation"] = paths[f"skill:{name}"] = prefix + call
        elif supported(upstream, host):
            found[name].update(install_hint(name, host))
    for entry in registry.query(provider="wstack"):
        copies = found[entry["upstream"]]["copies"]
        skills[entry["id"]] = bool(copies)
        if copies and entry["kind"] == "check":
            inside = Path(entry["upstream_path"]).relative_to(Path(upstreams()[entry["upstream"]]["skill_path"]).parent)
            script = Path(copies[0]["path"]).parent / inside
            skills[entry["id"]] = script.is_file()
            if not script.is_file():
                found[entry["upstream"]].setdefault("missing_files", []).append(entry["upstream_path"])
            paths[entry["id"]] = str(script)
    modules = {entry["python_module"]: importlib.util.find_spec(entry["python_module"]) is not None for entry in registry.query(provider="wstack") if entry.get("python_module")}
    return {"installed": any(skills.values()), "skills": skills, "upstreams": found, "python_modules": modules}, paths


def install_hint(name, host):
    """How the upstream itself says to install the skill on this host."""
    upstream = upstreams()[name]
    settings = upstream["hosts"][host]
    return {"repo": upstream["repo"], **{key: settings[key] for key in ("install", "install_project") if key in settings}}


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
