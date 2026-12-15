# Test workflows

A workflow is a test plan you keep with your project. `runt workflow` reads it on the host, runs the requested stages against a host or QNX binary, and publishes one report directory. No workflow server or Python installation on the target is needed.

```sh
./runt workflow workflows/release.json --dry-run       # validate and view the resolved plan
./runt workflow workflows/release.json --out reports   # creates reports/run-…/
./runt workflow checks.json --binary ./my_tests        # an application team's host tests
./runt workflow checks.json --target qemu --binary ./my_tests_qnx
```

The last command expects an x86_64 QNX 8 executable linked with this version of runt. In QEMU mode each executed stage boots a fresh image. Repeats within a stage share that boot but each test execution gets a separate process. The tool builds the example binary once per workflow if you don't supply your own.

## Define the stages

```json
{
  "version": 1,
  "name": "Driver readiness",
  "stages": [
    {"id": "smoke", "type": "smoke"},
    {"id": "unit", "type": "unit", "needs": ["smoke"]},
    {"id": "integration", "type": "integration", "needs": ["smoke"]},
    {"id": "load", "type": "stress", "needs": ["unit", "integration"], "repeat": 8, "seed": 42},
    {"id": "diagnostics", "type": "system", "when": "failure", "needs": ["smoke", "unit", "integration", "load"]},
    {"id": "final-smoke", "type": "smoke", "when": "always", "needs": ["diagnostics"]}
  ]
}
```

Stages run sequentially in file order. `needs` may reference earlier stage IDs. If omitted, it defaults to the preceding stage; `[]` defines an independent stage. The default `when: "success"` requires **all** named dependencies to have passed. `failure` requires at least one **direct** dependency to have failed or errored. `always` runs regardless. A bypassed stage is reported as skipped, with the reason. A successful diagnostic or final stage never clears an earlier failure.

| Stage field | Meaning |
|---|---|
| `id` | Unique identifier starting with a letter; letters, digits, `_` and `-` are allowed |
| `type`, `match` | Optional exact category and whole-name glob; when both are set, both must match |
| `source` | Optional exact registered source filename, as printed by `--list-cases`; the dashboard uses it to replay a single case even when names repeat across files |
| `repeat`, `seed` | 1–10,000 iterations; seed is an unsigned 32-bit integer (both default to 1). A stage may select up to 10,000 total executions |
| `timeout_ms` | Per-test watchdog; 1–3,600,000 ms, default 5,000 |
| `budget_s` | Total stage wall-clock budget, including image construction and boot; 1–86,400 s, default 300. Set `RUNT_BOOT_TIMEOUT_S` separately for QEMU sessions longer than 120 s |

Unknown fields, duplicate IDs, forward/cyclic dependencies, and invalid values are rejected before execution. An empty selection or **executed** stage with only skipped tests is an error, so an empty quality gate cannot silently pass. Exit `0` means success, `1` means a test failed, and `2` means a configuration, build, execution, or report error. Reports are also produced for stage errors and build failures.

For host workflows, `{"id":"cmake","runner":"ctest","test":"buffer.capacity[fixed]"}` selects an exact CTest registration; omitting `test` runs the registered suite. CTest stages accept `id`, `runner`, `test`, `when`, `needs` and `budget_s`. They use `--ctest-build DIR` and optional `--ctest-config CONFIG` and have no native seed, iteration override or runt watchdog. Native and CTest stages may depend on each other. See [the dashboard guide](dashboard.md#bring-a-cmake-project).

## Stress tests and replay

Declare `RUN_TEST_TYPE(my_test, stress)`. Inside the test, `runt_seed(ctx)` supplies the base seed plus the zero-based iteration offset, wrapping at 32 bits; `runt_iteration(ctx)` starts at 1. Use the seed to generate the input. Repeating an unseeded test still executes it multiple times but does not create new inputs automatically. The example [`seeded_fifo_pressure`](../tests/test_workloads.c) checks data, size and error returns after every operation, including full and empty states.

If the report identifies seed 47 as failing, replay its input directly:

```sh
./runt_test --type=stress --match=seeded_fifo_pressure --seed=47
# On QNX:
./scripts/run_qemu.sh --type=stress --match=seeded_fifo_pressure --seed=47
```

Seeds replay generated inputs, not OS scheduling. Durations include process isolation overhead; they are not real-time latency benchmarks.

## Read a run

- **`index.html`** works offline. Start with the stage status and gate reasons, then inspect the breakdown by type and expand a stage for diagnostics, seeds and timings.
- **`summary.json`** records the resolved stages, target, outcome of each execution, counters and p50/p95/max duration by category. `mixed_results` identifies tests that both passed and failed across iterations in the **same stage**, with their failing seeds. Those are mixed outcomes, not proof of nondeterminism.
- **`junit.xml`** has one suite per stage. It preserves assertion failures, process errors, test skips and iteration identities. A bypassed stage has no fabricated test executions. An infrastructure error is represented by a synthetic runner error so CI can see it; that synthetic case is not counted as a test execution in the JSON.
- **`stages/<id>/`** holds the raw stage log, per-stage XML when available, and the serial log for QEMU. The workflow checks reported seeds, iteration coverage, case counts and exit status before accepting a stage result.
