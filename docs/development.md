# Development

## Layout

| Path | Contents |
| --- | --- |
| `bin/nstack` | launcher; finds the repository from its own path and runs `nstack.cli` |
| `nstack/` | the CLI and its modules: `classify` (types without `--type`), `reading` (the form of the host's reading and the checks on it), `router`, `registry`, `policy`, `state`, `budget`, `config`, `install`, `research`, `parallel`, `retro`, `text` (whether a text holds anything that a person can see), and `adapters/` for gstack, pstack, the separately installed skills (`separate_skills`), gbrain and the hosts |
| `registry/` | `upstreams.json` (pinned commits), `skills.json` (every routable entry point with side effects and host status), `capabilities.json` (who may own each capability) |
| `workflows/` | one TOML file per task type |
| `config/` | `default.toml`, `profiles/`, `routing.toml` (classifier rules and the cues of the writing hint), `protected.toml` (settings that proposals may not loosen) |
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

`tests/test_upstream_paths.py` checks that every `upstream_path` in `registry/skills.json` exists in the pinned checkouts, that pstack playbooks also exist in the generated Claude Code copy (`harness/pstack/claude-code`), that each skill of WStack and KStack still has its registered name and the files that `tests/fixtures/upstream_files.json` lists, and that each checkout is at the pinned commit. The same check runs on fake checkouts in every test run. The run on real checkouts is skipped unless you give them:

```sh
scripts/check_upstreams.sh ~/.cache/nstack-upstreams   # clones or fetches the pinned commits, then runs the test
# or, with checkouts you already have:
NSTACK_UPSTREAM_GSTACK=/path/to/gstack NSTACK_UPSTREAM_PSTACK=/path/to/cursor-plugins \
  python3 -m unittest tests.test_upstream_paths -v
```

The variables for the writing skills are `NSTACK_UPSTREAM_PAPER_WRITING`, `NSTACK_UPSTREAM_YOMIYASU`, `NSTACK_UPSTREAM_HUMANIZER`, `NSTACK_UPSTREAM_HUMANIZER_ACADEMIC` and `NSTACK_UPSTREAM_FIGURES4PAPERS`. Those for the Kaggle skills are `NSTACK_UPSTREAM_KAGGLE_DISCUSSION_SYNC`, `NSTACK_UPSTREAM_KAGGLE_WRITEUP_FETCH`, `NSTACK_UPSTREAM_KAGGLE_MODEL_SYNC` and `NSTACK_UPSTREAM_KAGGLE_MODEL_LEAK_SCAN`. For these, the test also compares the install command with the README, `needs` with the files that the page and the scripts use, and the defaults, the limits and the exit codes in the invocation with the page or the script. The test also compares the license of each writing and Kaggle skill with its checkout, and runs five scripts of paper-writing as the plan names them: the rubric at each stage, the question check, the empty concern sheet, the record and the packet. It starts the script of each Kaggle skill where no Python fits, which ends before any request. It sends nothing and starts no other program. Only the checkouts that you name are checked.

## Common changes

**Moving an upstream pin.**

1. Read the upstream diff, including hooks, install scripts and the skills NStack routes to.
2. Update `registry/upstreams.json`.
3. Run `python3 -m tests.test_upstream_paths --record` with the variables of the writing and Kaggle skills set that moved, as shown under [Upstream regression test](#upstream-regression-test). It writes the file list of each new checkout to `tests/fixtures/upstream_files.json`. The tests build their fake installs from that list.
4. Run the upstream regression test.
5. Fix renamed or removed paths in `registry/skills.json` and recheck each entry's side effects (commits, pushes, PRs, merges, memory writes) against the new text. For a writing skill, recheck `needs` and `mode_files`, and correct `USED_BY` in `tests/test_writing_detection.py`, which names the entries that need each file. For a Kaggle skill, recheck `needs`, the install command, the defaults, the limits, the exit codes and what the launcher says and does in `invoke` and in the done criteria of its capability, the versions and libraries in `notes` and in the README, the numbers in the README and in `docs/security.md` for what kaggle-model-leak-scan stores, and correct `NEEDS` in `tests/test_kaggle_skills.py`.
6. Update `docs/upstream-analysis.md`, `docs/compatibility.md` and the pin in the table of upstreams in `README.md`.

**Adding a registry entry.** Fill in every field: capabilities, side effects, inputs, outputs, permissions, done criteria, the invocation for each host, and the status on each host. Then run `bin/nstack registry validate` and the full test suite. `tests/test_docs_matrix.py` fails if `docs/compatibility.md` disagrees with the registry.

**Adding a writing skill.** This takes edits to `registry/` and a row in `docs/compatibility.md`.

1. Add the upstream to `registry/upstreams.json` under the name that users give in `skills.use`. That is the name of the skill folder, or of the repository if people know the skill by it, as for figures4papers. NStack takes the name that the `SKILL.md` must have from the folder in `skill_path`. If the two names differ, add them to `CALLED` in `tests/writing_fixtures.py`. Give the upstream `"provider": "wstack"`, the 40-character pin, `skill_path` and the license. Use `null` for the license when the repository has none.
   - Give each host the upstream's own install command, the `invocation` and the `locations` to search, in the order the host prefers them.
   - A location has a `scope` (`user` or `project`), a `path` and a `source`. Set `source` to `upstream` when the upstream text names the folder, and to `host` when only the host's convention does. A `*` in the path stands for a plugin version. A location can have its own `invocation`.
   - Give a host that the upstream does not document `"status": "unsupported"` and a note that says why.
2. Add its entries to `registry/skills.json` with `"provider": "wstack"` and `"upstream"`. In `invoke`, `{skill}` becomes the call for the host, `{entry_path}` becomes the path of the installed script and `{stage}` becomes the stage of the reading. In `needs`, list every other file of the skill that the entry runs or reads. If all modes of a skill share files, list those once in `mode_files` of the upstream. Use `suits` for the language or the kind of text, as fields of the reading with the values that the entry accepts, such as `{"language": ["en"], "document": ["paper"]}`. Use `only_if_asked` with a `reason` if the entry may own a step only when the user asks for its skill. Use `"gives_way": true` if naming the skill must not put this entry before the other owners.
3. Put each entry in the `owners` list of its capability, in order of preference.
4. Record the file list of the skill, as in step 3 of moving a pin.
5. Run `bin/nstack registry validate`, the full test suite and the upstream regression test.

Apart from `CALLED`, no test has a list of skills that you have to extend. `USED_BY` in `tests/test_writing_detection.py` states by hand which files the first five skills need, and you can add yours to it. The reading takes the names of the writing skills from the registry.

**Adding a Kaggle skill.** Follow the steps for a writing skill, with `"provider": "kstack"`, and with these differences.

- `suits`, `only_if_asked`, `gives_way` and `{stage}` belong to a reading, and a `kaggle-survey` plan has none.
- Give the host an `update` command next to `install`, which updates an installed copy that lacks files. Both name the folder of the first location, and so does the `note` that `separate_skills.py` adds. A plan offers `update` only for a clone on a branch.
- Say in `invoke` what the skill does by default, what its limits are, where its report gives its own time, and how the output shows which items succeeded. Say what each exit code means, and when a run with exit code 1 has no result.
- Do not write other rules about the end of a run. `RAN` in `nstack/router.py`, the skill, the README and the changelog name the same four ends, and a test compares them. If a skill ends in another way, say so in its `invoke`. The rule about a command that installs libraries goes by the words `needs Python` in the output and by the last line of that message, which the launcher of the four skills prints. A skill with another launcher needs the same words or a rule of its own.
- Give the skill a capability of its own with `evidence` and `done_when`, and add the capability to `builtin.investigate`, which stands in for the skill. Write into `done_when` only what both owners can meet. The router adds the criteria about the run or about the work by hand.
- Add a step to `workflows/kaggle-survey.toml` that names the entry as `owner`, and add the step to `requires` of `summary`. If the brief of the step asks for a file or names the run, give the step a second brief, `by_hand`, for the built-in agent, which only reads.
- List a location in the project only if the commands of the skill run from there.
- Add the skill to `NEEDS` and `ENTRY` in `tests/test_kaggle_skills.py` and to `STEPS` in `tests/test_kaggle_survey.py`.

**Adding a workflow.** Add `workflows/<task-type>.toml` and classifier rules in `config/routing.toml`, then extend the router tests. If the words of a request cannot tell the type from others, add the type to `ONLY_BY_NAME` in `nstack/classify.py` in place of rules, and a cue to a hint. The tests build every workflow under every profile, host and provider-availability combination, and fail on conflicting owners or on routing to an upstream orchestrator.

A step starts only when every step behind it is done or skipped. A skipped or forced step does not release the steps after it from what stands before it. In a writing workflow, `requires` names every step whose work the step reads. The table `ORDER` in `tests/test_writing_safeguards.py` states that order by hand, so change it together with the workflow file.

**Changing a writing workflow or the reading.** Nothing in NStack may decide from the text of a request what a writing plan does.

- `FIELDS` in `nstack/reading.py` lists the fields of each writing type, and the values of each field with the text that the form prints. Put the value that changes the least last. The form tells the host to take that one in doubt.
- A step that edits needs `grant`, the field of the reading that allows it. `EDITING` in `nstack/reading.py` lists the values that let a step edit files, and `SCOPES` says what the step may then change. Each editing step needs a field of its own, also when another step of the workflow edits the same text. A step that only carries out what the step before it decided shares the field of that step, as the drawing of a figure does with its design. If it may change less than the field allows, add its capability to `SCOPES`.
- A `when` table in a writing workflow lists fields and the values for which the step is in the plan. In `suits` of a registry entry, the field `grant` stands for the value of the field that the step names.
- Add the readings and the exact plans to `CONTRACT` in `tests/test_writing_plans.py`, and the steps that a grant reaches to `GRANTED`. The tests fail when `CONTRACT` leaves out a value of a field.
- `STAGES` in `nstack/reading.py` has the stages of the work, and `_stage` puts the usual one of a type last. A plan for a paper starts with the `field_rubric` step, whose invocation gets the stage as `{stage}`.
- A step that sends text to another model has the `paid_api` gate through `policy.paid`, which looks at its owner and at its capability. Keep one such step for each type, because an approval is recorded for the task and not for the step. `_end_yes` in `nstack/state.py` takes the approval off the tasks that you name, and off each child for a step of theirs with this gate. Call it in a new command after which the text may be another one or the step may start again. If the text may be another one, name the tasks from `_relatives_whose_text_may_change` too, which are the parent and the children whose text the step may have changed. Add the command to `commands` in `tests/test_yes_walk.py` and to the rule in `tests/yes_rule.py`. The rule stands there a second time and imports nothing of `nstack`, so that a mistake in the code is not in the rule too. The walk in `tests/test_yes_walk.py` runs each of its commands in the states of three families. It goes through every state of the two families with one child, and in the family with two children it stops after a number of states. It says how many states it found and in how many of them it ran every command. It names the shortest sequence of commands after which a step starts on an approval that should have ended, or an approval ends that should stand. `python3 -m tests.test_yes_walk 20000` walks further. `policy.might_change_files` says after which steps the text may be another one. For a step of an engineering plan it reads `read_only` in the registry entry of the owner.
- `COVERS` in `nstack/reading.py` says what a child may ask for under each value of its parent. Add a new field or value there, and to `LINES` in `tests/test_covers.py`. `COVERS_TOO` lists the kinds of edit that a step covers besides its own.
- `_bounds` in `nstack/router.py` holds the sentences that end every invocation of a writing step. When an upstream mode does some work without being asked, add a sentence there and to `SENTENCES` in `tests/test_writing_plans.py`, and not to one registry entry. If a sentence would also rule out what an owner needs for the work that was asked, give it an ending for the owners with that file, as `READS_BY_RATES` does for `wording.py`. The test builds the plan of every reading on every host. `LEFT_OUT` in the same file says what the rest of the invocation of each capability may not mention. A new capability needs a line there.
- A step whose brief works with a script of paper-writing needs a second brief, `by_hand`, for a user who refuses that skill. `RULED_OUT` in `nstack/reading.py` has the sentence that rules a refused skill out in every invocation, and `policy.check_child` looks for it in the plan of a child.
- `RESTRICTS` in `nstack/reading.py` finds the sentences that the host may not pass over. Add a word when it misses a restriction. A sentence that it finds for nothing costs the host one entry of `not_limits`. `SENTENCE_END` says where a sentence ends for this check. In doubt, let it go on, and do not add abbreviations for the sake of the briefs, because they quote whole paragraphs.
- `RULES` in `nstack/reading.py` is the number of the rules that a saved writing task was checked by. Raise it when a new plan allows less than a saved one, whether the change is in the reading, in `policy.check_child`, in a workflow, in the registry or in the router. The tasks with the earlier number then have to be planned again.

**Adding a command.** A command that does work for a task writes inside `state.working`, which asks the rule under the lock that replacing and closing a task take. Read every file and stream that the command was given before you enter it, and take everything about the task inside it. If the command writes in the project, name what it writes: `writes=state.EXPERIMENT`, or `writes=<step>` for the files of a step. If it waits for something else first, such as a lease, call `state.permit` before the wait too, so that it refuses early. A command that changes what a task may do, such as its status, takes `state.tasks_lock`. Start Git with `parallel.git`, which has a time limit. Add the command to `WORKS` in `tests/test_task_rule.py` with its arguments. Add a command that only shows, records or cleans up to `OPEN`, or to `OTHERS` when it takes no task. A test fails for a command that is in none of the three. The tests in `tests/test_tasks_lock.py` then check that the command gives up its wait and that nobody replaces the task before its effect is over. If the effect is not a write to the state of a task, add it to `EFFECTS` there.

**Changing the classifier.** The classifier chooses among nine types. Only `--type` reaches the writing types and `kaggle-survey`. `tests/fixtures/engineering_plans.json` holds what the last version without writing skills, `9574a9b`, does: its classifier rules, its plan for each type, and its plan for each request of `tests/fixtures/engineering_requests.txt` and `tests/fixtures/writing_requests.txt`, on two hosts, with all other providers installed and with none. The test compares every field of a plan, and leaves out only the hints. After you add a request or change a plan on purpose, record the file again as the first lines of `tests/engineering_plans.py` describe. Each line of the two lists is `type|request`. In the writing list, the type is the one that a host would choose, and no test checks it. `tests/test_kaggle_survey.py` has the requests that look like a survey, each with the type that it keeps.

## Release checklist

1. Full test suite and the upstream regression test pass.
2. Install dry-run, install, `doctor` and uninstall work in a throwaway project for both hosts.
3. The README, compatibility matrix and architecture component table describe only implemented behaviour.
4. Benchmark statements match recorded results.
5. `CHANGELOG.md` is updated.
6. Push and tag only with the maintainer's explicit go-ahead.
