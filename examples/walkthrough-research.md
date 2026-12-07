# Toy research record

These commands were run against a temporary task with a filled `experiment.toml` and a toy evaluator file. The toy spec asked whether B increases accuracy over baseline A, used train/dev/test split labels, two seeds, and a maximum of two trials. The output below is from the CLI; temporary paths, the task ID, timestamp and hash are omitted.

```text
$ nstack research init TASK
path: .../research/experiment.toml
$ nstack research validate TASK
valid: True
problems: []
$ nstack research freeze TASK
git_commit: None
generation: 1
$ nstack research trial TASK --hypothesis 'B increases accuracy' --phase exploratory --split dev --metric 0.8 --seed 1
trial_count: 1
max_trials: 2
warning: None
$ nstack research summary TASK
counts: {"exploratory": {"keep": 1, "discard": 0, "crash": 0}, "confirmatory": {"keep": 0, "discard": 0, "crash": 0}}
best_dev_by_hypothesis: {"B increases accuracy": 0.8}
failed_hypotheses: []
test_result_exists: False
warnings: ["single seed", "confirmatory count 0"]
statistics: No p-values are computed; statistical review is planned.
```

The temporary directory was not a Git repository, so the recorded commit was `None`. The trial used only the dev split. A test result would require a `final_test_set` approval and `research confirm`.
