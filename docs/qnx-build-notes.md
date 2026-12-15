# QNX build and verification

Verified on an Ubuntu 22.04 x86_64 build host with QNX SDP 8.0 (`com.qnx.qnx800`), the Linux `qcc` / GCC 12.2.0 toolchain, `com.qnx.qnx800.bsp.hw.x86_64`, `mkqnximage` and QEMU 6.2.0. The guest identified itself as `QNX noname 8.0.0 ... x86pc x86_64`.

The archived single-suite captures below predate the additional workflow workloads.

| Guest run | Passed | Skipped | JUnit failures | JUnit errors | Guest and harness exit |
|---|---:|---:|---:|---:|---:|
| Default | 14 | 4 opt-in demos | 0 | 0 | 0 |
| Both demos enabled, 500 ms per test | 14 | 0 | 1 | 3 | 1 |

```sh
. ~/qnx800/qnxsdp-env.sh
./scripts/run_qemu.sh --junit=green.xml
RUNT_DEMO_FAIL=1 RUNT_DEMO_FAULTS=1 ./scripts/run_qemu.sh --timeout-ms=500 --junit=faults.xml
```

The harness cross-compiles the suite, injects it into the guest IFS, and boots QEMU with `-kernel output/ifs.bin`. The guest runs the tests and writes its own XML; the host receives the report and exit code over serial. Guest networking isn't needed.

The [green serial transcript](../qemu/last-run.log) records the guest identity, TAP plan and exit code. In the [fault report](qnx-faults.xml), the ring-buffer assertion reports **got 8, want 9**. The next three cases stop by signal 15, exceed the 500 ms deadline, and exit with status zero before returning a test result. The final case passes, demonstrating recovery on the same boot. Both exported reports were parsed and checked on the build host.

## Workflow verification

`./runt workflow workflows/release.json --target qemu` ran the smoke, unit, pipe-integration, and stress stages. The first three selected 1, 14 and 1 test executions respectively. The stress stage ran eight 50,000-operation iterations with seeds 42–49. The run finished with **23 passed, 1 opt-in test skipped**, and the failure-only diagnostic stage was bypassed.

With `RUNT_DEMO_FAIL=1` the unit stage failed its intentional assertion. The independently gated integration stage passed, stress was bypassed, and the diagnostic stage ran. The workflow kept exit code **1** and produced the failure report.

## Browser verification

The separate [QNX IPC workflow](../workflows/qnx-ipc.json) exercises kernel messages using `ChannelCreate`, `ConnectAttach`, `MsgSend`, `MsgReceive` and `MsgReply`. In the negative-path case the server receives the request but deliberately withholds the reply; the client checks that `TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_REPLY, ...)` causes `MsgSend` to return `-1` with `ETIMEDOUT`. This is a passing contract test, distinct from runt's outer watchdog killing a hung test. The [unmodified serial transcript](qnx-ipc-serial.log) for `run-g4m4pqw8` contains two passes, per-case JUnit and guest exit `0` on QNX 8.0.0 x86_64. These cases are registered only in QNX builds.

The [dashboard browser check](../tests/check_dashboard_browser.py) used an SSH-forwarded loopback dashboard on the Linux SDP host. It discovered `smoke / buffer_ready` in a guest, selected it in the browser, observed the running stage and opened the completed result. The [original guest serial transcript](qnx-dashboard-serial.log) for `run-36iv5_vv` recorded:

```text
QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64
TAP version 13
1..1
ok 1 - buffer_ready
# 1 passed, 0 skipped, 0 failed, 1 total
```

The serial end marker was `== runt exit: 0 ==`; the exported per-stage JUnit recorded `tests/test_workloads.c`, type `smoke`, iteration `1`, seed `1`. The stage took 26.672 s including image preparation and boot. This is separate from the host-side seed-replay fixture.
