# Development

`nstack/` holds the CLI, planner, state, policy, research, parallel and retro modules. `registry/` pins upstream entry points. `workflows/` and `config/` are TOML. `rstack/skills/` and `skills/` are host skill templates. `tests/` contains standard-library unittest cases; `benchmarks/` holds fixtures and a paid-quota-gated runner.

Run `python3 -m unittest discover -s tests -v`. For upstream path regression checks, run `scripts/check_upstreams.sh /path/to/cache`; the script fetches pinned commits into that cache and runs `tests/test_upstream_paths.py` with the required environment variables. It needs network access unless the commits are already cached.

To bump a pin, update `registry/upstreams.json`, check the referenced paths at that commit, update the affected registry entries, and run the upstream regression test. Add a workflow as `workflows/<task-type>.toml`, then add router and policy tests. Add a skill entry in `registry/skills.json` with host statuses, invocation, side effects and done criteria; update `docs/compatibility.md` and run `tests/test_docs_matrix.py`.

Release checklist: run the full suite; verify registry paths at pinned commits; inspect installer dry run and uninstall; check docs against implemented commands; keep benchmark claims limited to recorded results; update `CHANGELOG.md`; obtain explicit authorization before any push or publication.
