"""Headless benchmark runner. Execute only with an explicit paid-quota flag."""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONDITIONS = {
    "vanilla": "",
    "gstack": "Use installed gstack leaf skills where appropriate. ",
    "pstack": "Use installed pstack playbooks where appropriate. ",
    "gstack-pstack": "Use installed gstack and pstack together without NStack routing. ",
    "nstack": "Use NStack adaptive routing and record the task. ",
    "nstack-gbrain-cold": "Use NStack with GBrain retrieval from an empty project source. ",
    "nstack-gbrain-warm": "Use NStack with GBrain retrieval from the seeded project source. ",
}


def tasks():
    return [(p.name, tomllib.loads((p / "task.toml").read_text()), p / "repo")
            for p in sorted((ROOT / "tasks").iterdir()) if (p / "task.toml").exists()]


def command(host, prompt, folder, model=None):
    if host == "claude": return ["claude", "-p", *(["--model", model] if model else []), prompt]
    return ["codex", "exec", "--skip-git-repo-check", "--cd", str(folder),
            *(["-m", model] if model else []), prompt]


def acceptance(folder, spec):
    p = subprocess.run(spec["acceptance"], cwd=folder, shell=True, capture_output=True, text=True)
    output = p.stdout + p.stderr
    match = re.search(r"Ran (\d+) tests?", output)
    n = int(match.group(1)) if match else None
    failures = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", output))
    rate = (n - failures) / n if n else None
    return {"success": p.returncode == 0, "test_pass_rate": rate, "acceptance_exit_code": p.returncode}


def changes(before, after):
    names = set(before) | set(after)
    changed = [name for name in names if before.get(name) != after.get(name)]
    added = removed = 0
    for name in changed:
        a = before.get(name, "").splitlines(); b = after.get(name, "").splitlines()
        import difflib
        for line in difflib.ndiff(a, b):
            if line.startswith("+ "): added += 1
            elif line.startswith("- "): removed += 1
    return len(changed), added, removed


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_text(errors="replace")
            for p in folder.rglob("*") if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts}


def initial_commit(folder, names):
    """Create the same isolated fixture commit for every condition of a task."""
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "add", "--", *sorted(names)], check=True)
    env = os.environ.copy()
    env.update(GIT_AUTHOR_DATE="2000-01-01T00:00:00+0000", GIT_COMMITTER_DATE="2000-01-01T00:00:00+0000")
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=NStack Benchmark",
                    "-c", "user.email=benchmark@example.invalid", "-c", "commit.gpgsign=false",
                    "commit", "-qm", "fixture"], env=env, check=True)
    return subprocess.run(["git", "-C", str(folder), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout.strip()


def usage(output):
    tokens = re.search(r'(?i)\b(?:total_tokens|tokens_used)\b[" ]*\s*[:=]\s*(\d+)', output)
    cost = re.search(r'(?i)\b(?:cost_usd|total_cost_usd)\b[" ]*\s*[:=]\s*([0-9.]+)', output)
    return int(tokens.group(1)) if tokens else None, float(cost.group(1)) if cost else None


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--list", action="store_true")
    mode = p.add_mutually_exclusive_group(); mode.add_argument("--dry-run", action="store_true"); mode.add_argument("--execute", action="store_true")
    p.add_argument("--i-understand-this-uses-paid-quota", action="store_true")
    p.add_argument("--host", choices=("claude", "codex"), default="codex")
    p.add_argument("--model", help="Exact host model ID; required for execution")
    p.add_argument("--results", default=str(ROOT / "results.jsonl"))
    args = p.parse_args(argv)
    if args.list:
        for name, spec, _ in tasks(): print(f"{name}: {spec['type']}")
        return 0
    if args.execute and not args.i_understand_this_uses_paid_quota:
        p.error("--execute requires --i-understand-this-uses-paid-quota")
    if args.execute and not args.model: p.error("--execute requires --model to hold the model fixed")
    if args.execute and not (os.environ.get("NSTACK_BENCH_GBRAIN_COLD_SOURCE") and os.environ.get("NSTACK_BENCH_GBRAIN_WARM_SOURCE")):
        p.error("--execute requires NSTACK_BENCH_GBRAIN_COLD_SOURCE and NSTACK_BENCH_GBRAIN_WARM_SOURCE")
    result_path = Path(args.results)
    for name, spec, source in tasks():
        for condition, prefix in CONDITIONS.items():
            with tempfile.TemporaryDirectory(prefix="nstack-bench-") as temp:
                folder = Path(temp) / "repo"; shutil.copytree(source, folder)
                source_name = (os.environ.get("NSTACK_BENCH_GBRAIN_WARM_SOURCE" if condition.endswith("warm") else "NSTACK_BENCH_GBRAIN_COLD_SOURCE", "")
                               if condition.startswith("nstack-gbrain") else "")
                prompt = prefix + (f"Use GBrain source {source_name}. " if condition.startswith("nstack-gbrain") and source_name else "") + spec["prompt"]
                cmd = command(args.host, prompt, folder, args.model)
                if not args.execute:
                    invocation = shlex.join(cmd)
                    if args.host == "claude": invocation = f"cd {shlex.quote(str(folder))} && {invocation}"
                    print(f"{name} {condition}: {invocation}")
                    continue
                before = snapshot(folder)
                fixture_sha256 = hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest()
                commit = initial_commit(folder, before)
                start = time.monotonic()
                try:
                    run = subprocess.run(cmd, cwd=folder, capture_output=True, text=True,
                                         timeout=spec["budget_minutes"] * 60)
                except subprocess.TimeoutExpired as error:
                    stdout = error.stdout.decode(errors="replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
                    stderr = error.stderr.decode(errors="replace") if isinstance(error.stderr, bytes) else (error.stderr or "")
                    run = subprocess.CompletedProcess(cmd, 124, stdout, stderr)
                wall = time.monotonic() - start
                accepted = acceptance(folder, spec)
                changed, added, removed = changes(before, snapshot(folder))
                tokens, cost = usage(run.stdout + run.stderr)
                row = {"task": name, "condition": condition, "host": args.host, "model": args.model,
                       "fixture_sha256": fixture_sha256, "budget_minutes": spec["budget_minutes"],
                       "initial_commit": commit,
                       "gbrain_source": source_name or None, **accepted, "wall_seconds": wall,
                       "files_changed": changed, "lines_added": added, "lines_removed": removed,
                       "human_interventions": 0, "model_exit_code": run.returncode,
                       "tokens": tokens, "cost_usd": cost, "usage_note": "measured from host output" if tokens is not None or cost is not None else "unmeasured"}
                result_path.parent.mkdir(parents=True, exist_ok=True)
                with result_path.open("a") as out: out.write(json.dumps(row) + "\n")
                print(json.dumps(row))
    return 0


if __name__ == "__main__": raise SystemExit(main())
