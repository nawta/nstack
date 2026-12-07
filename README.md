# NStack

NStack is a Python CLI and thin host skill that plans work across installed gstack, pstack, and optional GBrain. It records task state and applies advisory checks. It addresses competing top-level routers, duplicate steps with publication side effects, and the lack of a shared research record and memory contract. See [architecture](docs/architecture.md).

## Status and requirements

MVP, Python 3.11+, Git, and the Python standard library. Upstream packs are separate installs.

| Component | Status |
| --- | --- |
| Registry, classifier, router, workflows | implemented |
| Policy gates, task state, budget records | implemented; gates are advisory |
| gstack, pstack, host and GBrain adapters | implemented |
| Installer, uninstaller, doctor | implemented |
| RStack experiment plan, trials and reproducibility record | implemented |
| Parallel waves, worktrees, advisory locks, retro | implemented |
| Benchmark harness | implemented; no results yet |
| Novelty, statistical and paper review, research retro skills | planned |
| SSH and Slurm executors | planned |

## Install

From this checkout, inspect a project install first:

```sh
./install.sh --host both --scope project --project-dir "$PWD" --dry-run
./install.sh --host both --scope project --project-dir "$PWD"
./uninstall.sh --host both --scope project --project-dir "$PWD"
```

User scope requires explicit `--scope user --host claude|codex|both`; add `--link-cli` only if a user-scope CLI link is wanted. Run `bin/nstack doctor` to inspect availability. The installer does not run upstream installers.

## Use

Ask the host agent to use `/nstack` on Claude Code or `$nstack` on Codex. Examples:

| Request | Claude Code | Codex |
| --- | --- | --- |
| Fix a bug | `/nstack Fix the login crash and run tests` | `$nstack Fix the login crash and run tests` |
| Improve speed | `/nstack Speed up inference while preserving accuracy` | `$nstack Speed up inference while preserving accuracy` |
| Plan research | `/nstack Test whether the new model improves accuracy` | `$nstack Test whether the new model improves accuracy` |

The CLI can also be used directly: `bin/nstack plan "Fix the login crash" --json`, then use the returned task ID with `step`, `gate`, `state`, and `resume`.

| CLI group | Purpose |
| --- | --- |
| `classify`, `plan`, `status`, `show`, `resume`, `close` | Choose and inspect a workflow |
| `step`, `state`, `checkpoint` | Record progress and evidence |
| `approve`, `gate`, `budget` | Check approvals and limits |
| `registry`, `doctor`, `install`, `uninstall` | Inspect and install entry points |
| `memory` | Recall and explicitly approved GBrain writes |
| `research` | Create, freeze, run and summarize experiments |
| `parallel`, `worktree`, `lock` | Schedule and coordinate local work |
| `retro` | Review finished workflows and draft proposals |

## Configuration and hosts

Configuration uses TOML in `config/default.toml`, profile overlays in `config/profiles/`, and project overrides in `.nstack/config.toml`. Python 3.11 reads TOML with `tomllib`; YAML would require another dependency. The research profile is shown in [project-config.toml](examples/project-config.toml).

| Feature | Claude Code | Codex | Cursor | Other Skills-compatible agents |
| --- | --- | --- | --- | --- |
| NStack CLI | available | available | degraded (CLI only) | degraded (CLI only) |
| NStack installed skill | available | available | unsupported | unsupported |
| RStack skills | available | available | degraded (CLI only) | unsupported |
| gstack leaf skills | available | available | unsupported | unsupported |
| pstack playbooks | available; autopilot degraded | unsupported (built-in fallback) | available | unsupported |
| GBrain adapter | available if installed | available if installed | available if installed | available via CLI |

The [full compatibility matrix](docs/compatibility.md) follows `registry/skills.json`. Pinned upstream versions are gstack `1.109.0.0` (`5a0f2a3`), pstack `0.15.51` (`ab87fbc`), GBrain `af096d4` (tested `0.60.806.0` and `0.60.809.0`), and reference-only autoresearch `228791f`. The full hashes are in `registry/upstreams.json`.

`lock acquire` creates an advisory CLI lease under `~/.nstack/locks`. Release it with `lock release`; an unreleased lease expires after 12 hours. Code using `held_lock` holds a process-scoped `fcntl` lock until its context exits.

Approvals are advisory. See [security](docs/security.md) for controls and limits. [Benchmarks](benchmarks/README.md) have no results yet; execution requires user approval because it consumes paid model quota.

NStack is MIT licensed. Upstreams retain their own licenses; NStack copies no upstream code.
