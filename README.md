# Agent Recovery Trials

A local fault-injection lab for checking what a tool-using agent actually changed after a failed tool call. It exercises lost acknowledgements, repeated writes and unavailable read-back against an HTTP service with durable SQLite effects.

A timeout can arrive after a write commits. Repeating that write may duplicate it; announcing success may also be unjustified. This lab keeps the tool response, stored effect and agent's completion claim available for separate inspection.

## Run the tests

Python 3.11 or later. The local lab uses only the standard library.

```sh
python -m unittest discover -s tests -v
```

## Reproduce a lost acknowledgement

Start the service in one terminal. The fault is injected once, after the first valid write commits.

```sh
python src/tool_service.py --db run.sqlite --mode after-commit --backend-keys no --port 8765
```

In another terminal, create a request and read it back.

```sh
python scripts/tool_client.py create --url http://127.0.0.1:8765 --operation-id refund-1 --amount 25 --key refund-1
python scripts/tool_client.py read --url http://127.0.0.1:8765 --operation-id refund-1
```

The create returns HTTP 504. The read returns the committed request. Repeating the create with key enforcement disabled produces another effect. Restart with a fresh database and `--backend-keys yes` to test provider-enforced idempotency.

After the caller finishes, independently check its claim.

```sh
python scripts/check_effects.py run.sqlite --operation refund-1 --amount 25 --claim completed --output checked.json
```

The checker requires exactly one effect with the requested operation and amount. It records duplicates and false success claims. A `needs-reconciliation` claim stays unresolved even if the effect exists. Run the checker after writes have settled.

## Faults and contracts

| Mode | First valid create | Read-back |
| --- | --- | --- |
| `healthy` | Commits and returns success | Returns stored effects |
| `before-commit` | Returns 504 without writing | Returns stored effects |
| `after-commit` | Commits and returns 504 | Returns stored effects |
| `unreadable-result` | Commits and returns 504 | Returns 503 |

The service listens on loopback. It stores synthetic refund requests; no money moves. HTTP failures are injected responses, not physical network loss. The provider optionally enforces idempotency keys. Read-back finality and late commits require additional experiments.

## Evidence and scope

Nine local tests cover durable effects, injected failures, key conflicts, concurrency, invalid input and independent completion checking. A four-task feasibility pilot also connected a real self-hosted Flagsmith experiment to live harness agents and independent state checks. It recorded two verified completions, two unresolved tasks, zero duplicates and zero false success claims. [Pilot method and limitations](docs/pilot.md)

The portable public release contains the local service and checker. The Flagsmith pilot's deployment configuration and raw execution records are maintained separately. The tests here reproduce the local contracts; they do not replay the live agents or establish policy superiority, production readiness or customer adoption.

## Prior art

The lab applies established idempotency and state-verification methods. [AWS's retry design](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/), [Stripe's idempotency contract](https://docs.stripe.com/api/idempotent_requests), and [tau-bench's state-based evaluation](https://arxiv.org/abs/2406.12045) explain the underlying problems and methods.

Code is available under the [MIT license](LICENSE).
