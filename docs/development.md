# Development

## Layout

| Path | Contents |
| --- | --- |
| `bin/nstack` | launcher; finds the repository from its own path and runs `nstack.cli` |
| `nstack/` | the CLI and its modules: `classify`, `router`, `registry`, `policy`, `state`, `budget`, `config`, `install`, `research`, `parallel`, `retro`, and `adapters/` for gstack, pstack, gbrain and the hosts |
| `registry/` | `upstreams.json` (pinned commits), `skills.json` (every routable entry point with side effects and host status), `capabilities.json` (who may own each capability) |
| `workflows/` | one TOML file per task type |
| `config/` | `default.toml`, `profiles/`, `routing.toml` (classifier rules), `protected.toml` (settings that proposals may not loosen) |
| `skills/`, `rstack/skills/` | skill templates; the installer fills in `{{NSTACK_CLI}}`, `{{HOST}}` and `{{INVOKE_PREFIX}}` |
| `benchmarks/` | comparison harness and fixture tasks |
| `tests/` | `unittest` tests |
| `scripts/check_upstreams.sh` | checks registry paths against the pinned upstream commits |

The code uses the Python 3.11 standard library only. Do not add third-party imports.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

Tests run in temporary directories; they set `NSTACK_STATE_ROOT`, pass `--home <tmp>` to the installer and use a fake `gbrain` script through `NSTACK_GBRAIN_BIN`. They make no network calls and do not touch your real home directory.

### Upstream regression test

`tests/test_upstream_paths.py` checks that every `upstream_path` in `registry/skills.json` exists in the pinned checkouts, that pstack playbooks also exist in the generated Claude Code copy (`harness/pstack/claude-code`), and that each checkout is at the pinned commit. It is skipped unless the checkouts are given:

```sh
scripts/check_upstreams.sh ~/.cache/nstack-upstreams   # clones or fetches the pinned commits, then runs the test
# or, with checkouts you already have:
NSTACK_UPSTREAM_GSTACK=/path/to/gstack NSTACK_UPSTREAM_PSTACK=/path/to/cursor-plugins \
  python3 -m unittest tests.test_upstream_paths -v
```

## Common changes

**Moving an upstream pin.**

1. Read the upstream diff, including hooks, install scripts and the skills NStack routes to.
2. Update `registry/upstreams.json`.
3. Run the upstream regression test.
4. Fix renamed or removed paths in `registry/skills.json` and recheck each entry's side effects (commits, pushes, PRs, merges, memory writes) against the new text.
5. Update `docs/upstream-analysis.md` and `docs/compatibility.md`.

**Adding a registry entry.** Fill in every field: capabilities, side effects, inputs, outputs, permissions, done criteria, the invocation for each host, and the status on each host. Then run `bin/nstack registry validate` and the full test suite. `tests/test_docs_matrix.py` fails if `docs/compatibility.md` disagrees with the registry.

**Adding a workflow.** Add `workflows/<task-type>.toml` and classifier rules in `config/routing.toml`, then extend the router tests. The tests build every workflow under every profile, host and provider-availability combination, and fail on conflicting owners or on routing to an upstream orchestrator.

**Changing the classifier.** Add the request to the classifier tests with its expected type. Keep English and Japanese patterns.

## Release checklist

1. Full test suite and the upstream regression test pass.
2. Install dry-run, install, `doctor` and uninstall work in a throwaway project for both hosts.
3. The README, compatibility matrix and architecture component table describe only implemented behaviour.
4. Benchmark statements match recorded results.
5. `CHANGELOG.md` is updated.
6. Push and tag only with the maintainer's explicit go-ahead.
