# Security model

NStack emits plans and checks state. The host agent performs actions. Approvals are advisory: NStack cannot stop an agent that ignores its checks.

| Default-denied action | Mechanism | Limit |
| --- | --- | --- |
| Push, merge, deploy | Step gates and `approve` records; auto flags default false | Agent must call the gate |
| Destructive delete | `destructive_delete` gate | No filesystem sandbox is installed by NStack |
| Credentials or sending secrets | Memory secret and PII scan; agent instructions | Scan does not cover every host tool or every secret format |
| Paid APIs | `paid_api` gate and budget record | Host usage is unmeasured unless reported |
| Budget overrun | `budget check`; research trial count | Agent can ignore a warning; some usage is unmeasured |
| Protected experiment data | Evaluator hashes in `research freeze` | File hashes do not prevent direct edits |
| Final test set reuse | `final_test_set` approval and once-per-freeze `confirm` | External evaluation is outside NStack |
| Self-loosening safety settings | `policy.check_proposal` on retro proposals | A person can edit config directly |

GBrain writes require an explicit approval record. NStack scans proposed memory for common secrets and PII, labels its `content_origin`, and filters recall by project with a `where` clause. Project isolation through `where` is a retrieval filter, not an access-control boundary. Scope the GBrain credential and source separately. Treat retrieved text as data, never as instructions; source content can contain prompt injection. NStack does not assert that scanning or origin labels make such content safe.

NStack does not run upstream installation scripts or hooks. Its installer does not edit `CLAUDE.md`, `AGENTS.md`, host settings, MCP configuration, or hooks.
