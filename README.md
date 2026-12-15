# runt

`runt` runs C tests **on QNX 8.0**, including on an x86_64 guest in QEMU. Each test gets its own process and deadline. If one test dies or hangs, the next test still runs. The parent prints TAP on the serial console and can write JUnit XML for CI. The target runtime uses libc and libm; the QEMU harness needs Python 3 only on the Linux build host.

## Open the local dashboard

```sh
./runt dashboard
```

Open **http://127.0.0.1:8765/**. Run the included release plan or discover individual tests, edit stages and failure branches visually, and follow a run through build, execution and reporting. A failing case has a **Rerun with this seed** button. Host mode needs a host C compiler and Make for the example suite. For QNX, start the dashboard on the Linux SDP build host; the target picker runs the real QEMU harness. See the [dashboard guide](docs/dashboard.md) for SSH forwarding, custom binaries and a reproducible failure demo.

## Automate a release workflow

The dashboard can also [run an existing host CTest suite, compare two runs and save a failure as a regression](docs/dashboard.md#compare-runs-and-keep-a-regression). For QNX-native IPC, `./runt workflow workflows/qnx-ipc.json --target qemu` checks request/reply and an intentionally withheld reply; see the [actual guest serial output](docs/qnx-ipc-serial.log).

```sh
./runt workflow workflows/release.json                 # build and run on this host
./runt workflow workflows/release.json --target qemu   # execute on QNX 8.0
```

The included [release workflow](workflows/release.json) runs a smoke check, then unit and integration stages. Stress tests run only if both pass. Each of eight stress iterations checks 50,000 seeded push/pop operations against an independent FIFO. A failure triggers a diagnostic stage. Every run prints the path to an offline **HTML report**, with a **JSON summary**, **combined JUnit XML**, and separate stage logs alongside it.

Edit the JSON to define your own stages, dependencies, test types, timeouts, repeats, and seeds. Pass `--binary PATH` to use your own runt-linked executable. See the [workflow guide](docs/workflows.md) for configuration, reporting and stress replay.

## Try it on your workstation

```sh
make host                                      # build and run the example suite
./runt_test --list                             # discover tests without executing them
./runt_test --list-types                       # discover the categories in this binary
./runt_test --list '--match=ringbuf_*'          # filter by shell-style name glob
./runt_test '--match=ringbuf_*' --timeout-ms=500 --junit=results.xml
make check                                     # host-only CLI and fault/report integration checks
```

## Run it on QNX with no board

On a Linux x86_64 host, install QNX SDP **8.0**, its **x86_64 BSP**, the **QEMU quickstart** package, `qemu-system-x86_64`, GNU Make and Python 3. The harness builds with `qcc`, adds the binary to a boot image with `mkqnximage`, and boots the **QNX kernel**, not the host binary.

```sh
. ~/qnx800/qnxsdp-env.sh
./scripts/run_qemu.sh --junit=results.xml
```

`results.xml` is written on the **host**, including on a failing run. The harness takes the same `--list`, `--match=GLOB`, `--timeout-ms=N` and `--junit=PATH` options as the test binary. Use `--keep` to retain the generated image. A missing guest exit record is a harness error, even if some TAP lines said `ok`.

**Try the fault demo:** this invocation is supposed to return `1`. Look for the passing `isolation_next_test_runs` immediately after the three process errors.

```sh
RUNT_DEMO_FAIL=1 RUNT_DEMO_FAULTS=1 ./scripts/run_qemu.sh --timeout-ms=500 --junit=faults.xml
```

See the [passing QNX console log](qemu/last-run.log), [actual fault-run JUnit report](docs/qnx-faults.xml), and [verification notes](docs/qnx-build-notes.md).

## Write a test

```c
#include "runt.h"

RUN_TEST(sample_payload)
{
    const unsigned char got[] = {0x51, 0x00, 0x58};
    const unsigned char expected[] = {'Q', 0, 'X'};
    RUNT_ASSERT_MEMEQ(got, expected, sizeof got);
    RUNT_ASSERT_NEAR(0.1 + 0.2, 0.3, 1e-12);
}
```

Add your source to `TEST_SRC` in the Makefile. `RUN_TEST` registers it before `main`; `runt_run_args(argc, argv)` handles the CLI, and the existing `runt_run()` API runs all tests with defaults. To embed runt in another project, link `src/{runt,assertions,isolate,report}.c` and `-lm`, and add `include/` to the header search path. To switch a direct Make build between host and target compilers, run `make clean` first.

`RUN_TEST(name)` defaults to type `unit`. Use `RUN_TEST_TYPE(name, integration)` (or `smoke`, `stress`, `system`, or your own category) to select it with `--type=integration`. Types describe the workload; they do not change its assertions or isolation.

| Assertion family | `RUNT_ASSERT` suffixes | Behavior |
|---|---|---|
| Conditions and pointers | (none), `_TRUE`, `_FALSE`, `_NULL`, `_NOT_NULL` | Stop at the first false expectation |
| Numbers | `_EQ`, `_NE`, `_LT`, `_LE`, `_GT`, `_GE`, `_NEAR` | `EQ`/`NE` compare signed integer values; `NEAR(a,b,tol)` takes an absolute, finite, nonnegative tolerance |
| Text | `_STREQ`, `_CONTAINS` | Compare C strings or find a substring |
| Buffers | `_MEMEQ(a,b,n)`, `_ARRAY_EQ(a,b,n)` | Compare `n` bytes or `n` scalar elements; report the first differing index |

`RUNT_SKIP_IF(condition, "reason")` marks a skip in both TAP and JUnit. Assertions and skips report to the parent and stop that test process. Cases run **sequentially** in separate children of the single-threaded runner; they cannot share ordinary global mutations. The parent supervises the immediate test child. Tests that launch background services must arrange their own cleanup.

### Per-test fixtures

Use `RUN_TEST_FIXTURE(name, category, setup, teardown)` with functions of type `void hook(runt_ctx *ctx)`; either hook may be `NULL`. Setup, body and teardown run in the same isolated child with the same seed on each iteration. A failed or skipped setup bypasses the body. Teardown runs once on normal return, assertion or skip, even after partial setup, so initialize resource handles before acquiring them. A teardown assertion fails the case but does not overwrite an earlier assertion. A killed, crashed or prematurely exited child cannot run a teardown hook. The [QNX IPC tests](tests/test_qnx_ipc.c) share a fixture that acquires and releases a private channel and connection.

## CI contract

- **Selection:** glob matches apply to the whole test name. Quote globs to keep your shell from expanding them. No matches return `2`, so a typo cannot turn a build green.
- **Deadline:** `--timeout-ms=N` sets the budget **per test** (default `5000`, range `1..3600000`). The parent uses a monotonic clock, kills and reaps an overdue test, then continues. Timings include process startup and supervision; they are not real-time latency benchmarks. Separately, `RUNT_BOOT_TIMEOUT_S` controls the whole QEMU session (default `120`).
- **Reports:** TAP goes to stdout. `--junit=PATH` adds a testcase and elapsed time per selected test: assertions are `<failure>`, signals/timeouts/premature exits are `<error>`, and skips are `<skipped>`. `--list` does not run tests or create a report.
- **Exit status:** `0` = all selected tests passed or skipped; `1` = test failure or process fault; `2` = invalid options, empty selection, or runner/reporting error.

MIT licensed. Built for the QNX Global Hackathon, Developer Tooling & Host Tools.
