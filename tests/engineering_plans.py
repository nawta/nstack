"""Plans for software and research requests, the same ones for whichever `nstack` Python imports.

The fixture tests/fixtures/engineering_plans.json holds what 9574a9b does, the last version without writing skills:
the rules of its classifier, its plan for each task type, and the plan that it gives to each request of
engineering_requests.txt and writing_requests.txt when nobody names a type. A plan is kept whole, with its
classification, warnings and skipped steps. Only the hint, which that version does not have, is left out. To record a
version, run this file with a checkout of that version first on the path:

    PYTHONPATH=<checkout> python3 tests/engineering_plans.py > tests/fixtures/engineering_plans.json
"""
import functools
import json
import tempfile
import tomllib
from pathlib import Path
from unittest.mock import patch

from nstack import registry, router
from nstack.paths import repo_root

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TYPES = ("product-development", "feature", "bug-fix", "performance", "autonomous", "refactoring", "research", "investigation", "review-only")
# The second request turns on the steps for a user interface, a high risk and a paper.
REQUESTS = {"small": "Implement a small change", "wide": "Implement the payment UI change for the paper"}
SETUPS = [(host, installed) for host in ("claude", "codex") for installed in ("all", "none")]


def requests(name):
    """The (type, request) pairs of a list of requests."""
    return [line.split("|", 1) for line in (FIXTURES / f"{name}_requests.txt").read_text(encoding="utf-8").splitlines()]


def playbooks(folder):
    """Files for the pstack playbooks, without which no plan uses pstack."""
    paths = {}
    for entry in registry.query(provider="pstack"):
        if entry["kind"] == "playbook":
            path = Path(folder, Path(entry["upstream_path"]).name)
            path.write_text("fake\n")
            paths[entry["id"]] = str(path)
    return {**paths, "poteto_mode": str(Path(folder, "SKILL.md")), "playbooks_dir": str(folder)}


def availability(folder, installed):
    providers = {**dict.fromkeys(("gstack", "pstack", "gbrain", "rstack"), installed), "wstack": True, "builtin": True}
    return {"providers": providers, "paths": playbooks(folder) if installed else {}}


def _planner():
    """The temporary folder of the fake playbooks, and a function that returns whole plans with the path of that folder taken out."""
    folder = tempfile.TemporaryDirectory()
    available = {installed: availability(folder.name, installed == "all") for installed in ("all", "none")}

    def plan(request, host, installed, **overrides):
        found = router.build_plan(request, "engineering", available[installed], host, {"state_root": folder.name, **overrides})
        found = json.loads(json.dumps(found).replace(folder.name, "<playbooks>"))
        found["classification"].pop("writing_hint", None)
        return found

    return folder, plan


def rules():
    """The patterns and the weights that choose one of TYPES."""
    return [rule for rule in tomllib.loads((repo_root() / "config/routing.toml").read_text(encoding="utf-8"))["rules"] if rule["type"] in TYPES]


def plans():
    """The plan of each task type, by host, installed providers, request and type."""
    folder, plan = _planner()
    with folder:
        return {f"{host} {installed} {label} {kind}": plan(request, host, installed, type=kind)
                for host in registry.HOSTS for installed in ("all", "none") for label, request in REQUESTS.items() for kind in TYPES}


def unforced():
    """The plans of each request when nobody names a type, one for each of SETUPS."""
    folder, plan = _planner()
    # The registry does not change here, and reading it again for each of 3,000 plans takes most of the time.
    with folder, patch.object(registry, "load", functools.cache(registry.load)):
        return {request: [plan(request, *setup) for setup in SETUPS] for _, request in [*requests("engineering"), *requests("writing")]}


def read(text):
    """The parts of a recorded fixture, in the forms that rules(), plans() and unforced() return."""
    recorded = json.loads(text)

    def whole(classification, number):
        plan = recorded["plans"][number]
        return {**plan, "classification": recorded["classifications"][classification], "steps": [recorded["steps"][step] for step in plan["steps"]]}

    return recorded["rules"], {name: whole(*numbers) for name, numbers in recorded["types"].items()}, {request: [whole(first, number) for number in numbers] for request, (first, *numbers) in recorded["requests"].items()}


if __name__ == "__main__":
    # Few parts differ between plans, so the file lists each step, each classification and each plan once, on a line of its own, and refers to them by number.
    lines = {"rules": [], "steps": [], "classifications": [], "plans": []}

    def number(part, value):
        line = json.dumps(value, ensure_ascii=False)
        if line not in lines[part]:
            lines[part].append(line)
        return lines[part].index(line)

    def numbers(*plans):
        """The number of the classification, which these plans share, and of each plan without it."""
        classification, = {number("classifications", plan.pop("classification")) for plan in plans}
        return [classification, *(number("plans", {**plan, "steps": [number("steps", step) for step in plan["steps"]]}) for plan in plans)]

    def table(rows):
        return "{\n" + ",\n".join(f"{json.dumps(name, ensure_ascii=False)}: {json.dumps(row)}" for name, row in rows.items()) + "\n}"

    for rule in rules():
        number("rules", rule)
    by_type = table({name: numbers(plan) for name, plan in plans().items()})
    by_request = table({request: numbers(*found) for request, found in unforced().items()})
    print("{" + "".join(f'"{name}": [\n' + ",\n".join(items) + "\n],\n" for name, items in lines.items()) + f'"types": {by_type},\n"requests": {by_request}}}')
