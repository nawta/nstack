# Bug fix plan

Command run in this checkout:

```sh
bin/nstack plan 'Fix an off-by-one bug in inclusive_sum and run tests' --type bug-fix --host codex --no-save --json
```

Trimmed real JSON output (step fields not shown here are unchanged by trimming):

```json
{
  "task_type": "bug-fix",
  "classification": {"task_type": "bug-fix", "risk": "medium", "size": "small"},
  "profile": "engineering",
  "host": "codex",
  "steps": [
    {"id": "fix", "owner": "builtin.implement", "status": "degraded", "requires": [], "fallback_used": true},
    {"id": "verify", "owner": "builtin.test", "status": "available", "requires": ["fix"], "fallback_used": false},
    {"id": "open_pr", "owner": "builtin.open-pr", "status": "degraded", "requires": ["verify"], "gates": ["open_pr", "push"], "fallback_used": true}
  ],
  "skipped_steps": [],
  "warnings": []
}
```

Codex uses the built-in fallback for the pstack fix and PR steps because pstack upstream has no supported Codex adapter. The publication gate remains pending until approved.
