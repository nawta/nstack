"""Plans for software and research requests, the same ones for whichever `nstack` Python imports.

The fixture tests/fixtures/engineering_plans.json holds the plans of 9574a9b, the last version without writing skills.
To record the plans of a version, run this file with a checkout of that version first on the path:

    PYTHONPATH=<checkout> python3 tests/engineering_plans.py > tests/fixtures/engineering_plans.json
"""
import json
import tempfile
from pathlib import Path

from nstack import registry, router

TYPES = ("product-development", "feature", "bug-fix", "performance", "autonomous", "refactoring", "research", "investigation", "review-only")
# The second request turns on the steps for a user interface, a high risk and a paper.
REQUESTS = {"small": "Implement a small change", "wide": "Implement the payment UI change for the paper"}


def playbooks(folder):
    """Files for the pstack playbooks, without which no plan uses pstack."""
    paths = {}
    for entry in registry.query(provider="pstack"):
        if entry["kind"] == "playbook":
            path = Path(folder, Path(entry["upstream_path"]).name)
            path.write_text("fake\n")
            paths[entry["id"]] = str(path)
    return {**paths, "poteto_mode": str(Path(folder, "SKILL.md")), "playbooks_dir": str(folder)}


def plans():
    """Every step of every plan as the caller sees it, by host, installed providers, request and task type."""
    with tempfile.TemporaryDirectory() as folder:
        paths, found = playbooks(folder), {}
        for host in ("claude", "codex", "cursor"):
            for installed in ("all", "none"):
                providers = {**dict.fromkeys(("gstack", "pstack", "gbrain", "rstack"), installed == "all"), "wstack": True, "builtin": True}
                for label, request in REQUESTS.items():
                    for kind in TYPES:
                        plan = router.build_plan(request, "engineering", {"providers": providers, "paths": paths if installed == "all" else {}}, host, {"type": kind, "state_root": folder})
                        found[f"{host} {installed} {label} {kind}"] = json.loads(json.dumps(plan["steps"]).replace(folder, "<playbooks>"))
        return found


def read(text):
    """The plans of a recorded fixture, in the form that plans() returns."""
    recorded = json.loads(text)
    return {key: [recorded["steps"][number] for number in numbers] for key, numbers in recorded["plans"].items()}


if __name__ == "__main__":
    # Few steps differ between plans, so the file lists each step once, on a line of its own, and each plan as numbers in that list.
    lines, numbered = [], {}
    for name, steps in plans().items():
        numbered[name] = []
        for line in (json.dumps(step, ensure_ascii=False) for step in steps):
            if line not in lines:
                lines.append(line)
            numbered[name].append(lines.index(line))
    print('{"steps": [\n' + ",\n".join(lines) + '\n],\n"plans": {\n' + ",\n".join(f"{json.dumps(name)}: {numbers}" for name, numbers in numbered.items()) + "\n}}")
