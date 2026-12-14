# runt

A tiny, dependency-free xUnit-style **test runner that runs on QNX 8.0**.

Write tests as ordinary C functions, link them together, and `runt` discovers
and runs them, printing **TAP** (Test Anything Protocol) to stdout. It is built
for embedded QNX work where you want real tests executing on the target — not
mocks on your desktop — and you have no board on your desk.

The whole thing is three small files (`runt.h`, `runt.c`, and your tests) with
no third-party dependencies. It links cleanly into a QNX image and its TAP
output is readable on a plain serial console.

```
TAP version 13
1..12
ok 1 - assert_eq_passes_on_equal
ok 2 - assert_ne_passes_on_different
...
ok 11 - ringbuf_clear_resets
not ok 12 - ringbuf_known_limitation_fails_on_purpose
  ---
  location: 'tests/test_ringbuf.c:128'
  message: "ringbuf_count(&rb) == RINGBUF_CAPACITY + 1 (got 8, want 9)"
  ...
# 11 passed, 0 skipped, 1 failed, 12 total
```

## Why

QNX targets are often physically remote, and interactive debugging on a board is
slow. `runt` lets you:

- write normal C tests against your code,
- build them with the **QNX 8.0 toolchain** (`qcc`),
- boot them in **QEMU** with no hardware,
- and get a machine-readable pass/fail result you can gate CI on.

## Features

- **Link-time test discovery.** `RUN_TEST(name) { ... }` registers a test via a
  constructor, so `main()` just calls `runt_run()`.
- **Rich assertions.** `RUNT_ASSERT`, `RUNT_ASSERT_EQ`, `RUNT_ASSERT_NE`,
  `RUNT_ASSERT_STREQ`, `RUNT_ASSERT_TRUE`.
- **Failure unwinding.** A failed assertion stops that test immediately and the
  runner continues with the next one (via `setjmp`/`longjmp`, no C++ needed).
- **Per-test diagnostics.** Each failure reports the source location and values.
- **Skips.** `RUNT_SKIP_IF(cond, "reason")` marks a test as skipped.
- **TAP output.** `TAP version 13`, one `ok`/`not ok` line per test, and a plan.
- **Exit status.** Process exit code is `0` on pass, `1` if any test fails.

## Quick start

### On a host (fast smoke test, no QNX)

```sh
make host
```

This builds the tests with your desktop compiler and runs them natively so you
can iterate on test logic quickly.

### On QNX 8.0 (the real thing)

Prerequisites on a Linux build host:

| Component | Version / source |
|-----------|------------------|
| QNX SDP    | **8.0** (`com.qnx.qnx800`) |
| Target     | **x86_64** (`com.qnx.qnx800.bsp.hw.x86_64`) |
| Toolchain  | `qcc` / `ntox86_64-gcc` 12.2.0 from QNX SDP 8.0 |
| Emulator   | `qemu-system-x86_64` |
| Image tool | `mkqnximage` (from `com.qnx.qnx800.quickstart.qemu`) |

Make sure the QNX environment is sourced and the tools are on `PATH`:

```sh
. ~/qnx800/qnxsdp-env.sh
```

Build the binary for QNX:

```sh
make CC="$QNX_HOST/usr/bin/qcc"
file runt_test
# runt_test: ELF 64-bit LSB pie executable, x86-64, ...
#   interpreter /usr/lib/ldqnx-64.so.2
```

Run it on a real QNX 8.0 kernel inside QEMU:

```sh
./scripts/run_qemu.sh
```

The script builds `runt_test` with `qcc`, packages it into a bootable QNX 8.0
x86_64 image with `mkqnximage`, boots that image in QEMU, runs the suite, and
prints the captured TAP. It exits `0` on a full pass and `1` on any failure.

To see the failure-reporting path, force the deliberately-failing test to run:

```sh
RUNT_DEMO_FAIL=1 ./scripts/run_qemu.sh
```

## Writing tests

```c
#include <runt.h>

RUN_TEST(adder_works)
{
    RUNT_ASSERT_EQ(add(2, 2), 4);
}

RUN_TEST(strings_compare)
{
    RUNT_ASSERT_STREQ(greeting(), "hello");
}

RUN_TEST(needs_network)
{
    RUNT_SKIP_IF(getenv("HAS_NET") == NULL, "no network in this image");
    RUNT_ASSERT_TRUE(ping("10.0.0.1"));
}
```

Add your `tests/*.c` to `TEST_SRC` in the `Makefile`; `main.c` only calls
`runt_run()`.

## How the assertion unwinding works

Each test runs between `setjmp`/`longjmp`. On a failed assertion `runt_fail()`
records the first failure (location + message) and longjmps back to the runner,
which prints the TAP `not ok` block and moves to the next test. A skip uses a
distinct `longjmp` value so it is reported as `ok ... # SKIP` instead of a
failure. This keeps the framework to plain C with no exceptions and no global
error-handling boilerplate in your tests.

## Repository layout

```
include/runt.h      Public framework API and assertion macros
include/ringbuf.h   Example code under test
src/runt.c          Runner implementation (discovery, TAP, unwinding)
src/ringbuf.c       Example code under test
src/main.c          Entry point: return runt_run();
tests/              The test suites (runt self-tests + ringbuf tests)
scripts/run_qemu.sh Build for QNX 8.0, boot in QEMU, report TAP
qemu/last-run.log   Captured serial output from the most recent run
```

## License

MIT. See `LICENSE`.

---

Built for the **QNX Global Hackathon** — Developer Tooling & Host Tools.
