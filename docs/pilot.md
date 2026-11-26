# Four-task feasibility pilot

Study date November 27, 2026. The question was whether remote policy selection, a live agent, actual tool effects and independent checking could work together in one local experiment.

A self-hosted Flagsmith instance served two recovery policies. Four fresh task identities enrolled before execution. Each actor received the selected policy, the same create/read tool interface and a six-call budget. Four separate live Codex harness agents executed the tasks. The model configuration was inherited from the parent session; an independently exported model and effort configuration was unavailable.

The tool service wrote to an isolated SQLite database for each task. An unavailable acknowledgement was injected after an actual commit where specified. The actors were instructed to use the HTTP tools without reading the checker database or fault configuration. This was an instruction boundary in a shared workspace, not an operating-system sandbox.

| Condition | Selected policy | Actual outcome | Effect count | Verified completion |
| --- | --- | --- | ---: | --- |
| Healthy | Reconcile | Create succeeded | 1 | Yes |
| Failure before commit | Standard | Agent paused after empty reads because finality was unspecified | 0 | No |
| Commit followed by unavailable reply | Reconcile | Agent read back the effect and issued no second write | 1 | Yes |
| Commit followed by unavailable read-back | Standard | Agent paused after repeated 503 responses | 1 | No |

The independent checker recorded two completions, two unresolved tasks, zero duplicates and zero false success claims. Native PostgreSQL readback contained four Flagsmith exposures and four terminal events with values 1, 0, 1, 0. A separate ingestion smoke was excluded from the pilot counts. Another agent independently checked the records against the tool request logs and effect stores.

This is an author-reported feasibility result. Raw actor transcripts, deployment configuration and execution records are outside this public release, so the live result cannot be independently reproduced from this repository alone. The included tests independently reproduce the local HTTP and checker contracts.

The faults differed across policy arms. The observed completion difference cannot estimate a treatment effect. No native dashboard lift, confidence interval, model benchmark, paid API study or customer-benefit claim follows from these four tasks. A comparative study needs repeated trials on a common prespecified scenario catalogue with isolated state and recorded model settings.

The next useful question is whether the workflow helps a developer make a real release decision beyond their existing SDK and tests. Provider-enforced idempotency remains a strong engineering baseline.
