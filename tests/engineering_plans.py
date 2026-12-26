"""Plans for software and research requests, the same ones for whichever `nstack` Python imports.

The fixture tests/fixtures/engineering_plans.json holds what 9574a9b does, the last version without writing skills:
the rules of its classifier, its plan for each task type, and the type, the confidence and the plan that it gives to
each request of engineering_requests.txt and writing_requests.txt when nobody names a type. To record a version, run
this file with a checkout of that version first on the path:

    PYTHONPATH=<checkout> python3 tests/engineering_plans.py > tests/fixtures/engineering_plans.json
"""
import json
import tempfile
import tomllib
from pathlib import Path

from nstack import registry, router
from nstack.paths import repo_root

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TYPES = ("product-development", "feature", "bug-fix", "performance", "autonomous", "refactoring", "research", "investigation", "review-only")
# The second request turns on the steps for a user interface, a high risk and a paper.
REQUESTS = {"small": "Implement a small change", "wide": "Implement the payment UI change for the paper"}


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


def _steps(plan, folder):
    return json.loads(json.dumps(plan["steps"]).replace(folder, "<playbooks>"))


def rules():
    """The patterns and the weights that choose a type."""
    return tomllib.loads((repo_root() / "config/routing.toml").read_text(encoding="utf-8"))["rules"]


def plans():
    """Every step of every plan as the caller sees it, by host, installed providers, request and task type."""
    with tempfile.TemporaryDirectory() as folder:
        found = {}
        for host in ("claude", "codex", "cursor"):
            for installed in ("all", "none"):
                available = availability(folder, installed == "all")
                for label, request in REQUESTS.items():
                    for kind in TYPES:
                        plan = router.build_plan(request, "engineering", available, host, {"type": kind, "state_root": folder})
                        found[f"{host} {installed} {label} {kind}"] = _steps(plan, folder)
        return found


def unforced():
    """The type, the confidence and the steps of each request when nobody names a type."""
    with tempfile.TemporaryDirectory() as folder:
        available, found = availability(folder, True), {}
        for _, request in [*requests("engineering"), *requests("writing")]:
            plan = router.build_plan(request, "engineering", available, "claude", {"state_root": folder})
            found[request] = (plan["classification"]["task_type"], plan["classification"]["confidence"], _steps(plan, folder))
        return found


def read(text):
    """The parts of a recorded fixture, in the forms that rules(), plans() and unforced() return."""
    recorded = json.loads(text)
    steps = lambda numbers: [recorded["steps"][number] for number in numbers]
    return (recorded["rules"], {key: steps(numbers) for key, numbers in recorded["plans"].items()},
            {request: (kind, confidence, steps(numbers)) for request, (kind, confidence, numbers) in recorded["requests"].items()})


if __name__ == "__main__":
    # Few steps differ between plans, so the file lists each step once, on a line of its own, and each plan as numbers in that list.
    lines = []

    def numbered(steps):
        found = [json.dumps(step, ensure_ascii=False) for step in steps]
        lines.extend(line for line in found if line not in lines)
        return [lines.index(line) for line in found]

    def table(rows):
        return "{\n" + ",\n".join(f"{json.dumps(name, ensure_ascii=False)}: {json.dumps(row)}" for name, row in rows.items()) + "\n}"

    by_type = {name: numbered(steps) for name, steps in plans().items()}
    by_request = {request: [kind, confidence, numbered(steps)] for request, (kind, confidence, steps) in unforced().items()}
    listed = {"rules": [json.dumps(rule, ensure_ascii=False) for rule in rules()], "steps": lines}
    print("{" + "".join(f'"{name}": [\n' + ",\n".join(items) + "\n],\n" for name, items in listed.items()) + f'"plans": {table(by_type)},\n"requests": {table(by_request)}}}')
