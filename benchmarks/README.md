# Benchmark harness

No results exist yet. Running the agents consumes paid model quota and requires the user's approval.

Conditions are: (1) vanilla agent, (2) gstack only, (3) pstack only, (4) gstack and pstack without NStack routing, (5) NStack adaptive, and (6) NStack with GBrain cold and warm. Prepare two isolated project sources with the same permissions. Leave cold empty. Seed warm with task-relevant, user-approved notes before the run. Set `NSTACK_BENCH_GBRAIN_COLD_SOURCE` and `NSTACK_BENCH_GBRAIN_WARM_SOURCE` to their source IDs. Record source permissions and seed content with each study result.

Use the same model, task prompt, initial fixture commit, time and token budget, host, and acceptance command for every condition. On execution the runner creates an isolated Git commit in each temporary fixture copy with fixed commit metadata, then records its SHA. It never commits to the NStack checkout. Randomize condition order in a real study and repeat across seeds. The harness currently uses fixed order and does not create GBrain sources, so its output is a pilot until those controls are supplied.

Metrics: acceptance success, test pass rate, wall time, files changed, lines added and removed, human interventions, tokens and cost when the host exposes them. The headless harness records zero interventions and marks unavailable token and cost values `unmeasured`.

`python3 benchmarks/run.py --list` lists tasks. `python3 benchmarks/run.py --dry-run` prints commands. `--execute --i-understand-this-uses-paid-quota --model MODEL_ID` runs them with each task's wall-time limit and writes JSON lines. The host must be configured with the same token budget for every condition; the runner cannot set a common token cap across host CLIs.
