# runt build & run notes for QNX 8.0

This file records the exact environment and steps used to verify that `runt`
builds with the QNX 8.0 toolchain and runs on a real QNX 8.0 kernel under QEMU.

## Environment used

- QNX SDP **8.0** (`com.qnx.qnx800` baseline `8.0.0.00141`)
- QNX Education / non-commercial license, activated in QNX Software Center
- Target BSP: **x86_64** (`com.qnx.qnx800.bsp.hw.x86_64`)
- Host toolchain: `qcc` / `ntox86_64-gcc` **12.2.0** (Linux x86_64 host)
- QEMU quickstart: `com.qnx.qnx800.quickstart.qemu` (provides `mkqnximage`)
- Emulator: `qemu-system-x86_64` **6.2.0**
- Host OS for the build: Ubuntu 22.04 (x86_64)

## What `scripts/run_qemu.sh` does

1. Builds `runt_test` with `qcc` against `$QNX_TARGET`/`$QNX_HOST`.
2. Creates a fresh x86_64 QEMU image with `mkqnximage`.
3. Injects the binary at `/runt/runt_test` in the IFS and appends a startup hook
   that runs it and echoes its exit status.
4. Rebuilds the image and boots it with `qemu-system-x86_64 -kernel output/ifs.bin`.
5. Reads the serial console, prints the TAP section, and classifies the run.

## Verified results

Default run (all good):

```
1..12
ok 1 - assert_eq_passes_on_equal
...
ok 12 - ringbuf_known_limitation_fails_on_purpose # SKIP ...
# 11 passed, 1 skipped, 0 failed, 12 total
== runt exit: 0 ==
RESULT: PASS
```

`RUNT_DEMO_FAIL=1` run (failure reporting):

```
not ok 12 - ringbuf_known_limitation_fails_on_purpose
  ---
  location: 'tests/test_ringbuf.c:128'
  message: "ringbuf_count(&rb) == RINGBUF_CAPACITY + 1 (got 8, want 9)"
  ...
# 11 passed, 0 skipped, 1 failed, 12 total
== runt exit: 1 ==
RESULT: FAIL
```

The `qemu/last-run.log` file in this repo is the captured serial output of the
default (passing) run.
