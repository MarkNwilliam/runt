#!/bin/bash
#
# run_qemu.sh - build runt with the QNX toolchain, package it into a bootable
# QNX 8.0 image, boot that image in QEMU, and report the TAP result.
#
# No hardware is required: the test binary really executes on QNX 8.0 inside
# QEMU, and its TAP output is captured from the emulated serial console.
#
# Verified on: QNX SDP 8.0.0, Ubuntu 22.04 host, qemu-system-x86_64 6.2,
#              mkqnximage from com.qnx.qnx800.quickstart.qemu.
#
# Requirements on the Linux build host:
#   * QNX SDP 8.0 installed and qnxsdp-env.sh sourced (sets QNX_HOST/QNX_TARGET)
#   * qemu-system-x86_64 and mkqnximage on PATH
#
# Usage:
#   ./scripts/run_qemu.sh           # build, boot, report PASS/FAIL
#   ./scripts/run_qemu.sh --keep    # keep the build directory for inspection
#
# Exit status: 0 on full pass, 1 on any failing test, 2 on setup errors.

set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${RUNT_QEMU_DIR:-$HERE/qemu/build}"
KEEP=0
[ "${1:-}" = "--keep" ] && KEEP=1

# --- locate the QNX environment ------------------------------------------------
if [ -z "${QNX_HOST:-}" ]; then
    for env in "$HOME"/qnx800/qnxsdp-env.sh /opt/qnx800/qnxsdp-env.sh; do
        if [ -f "$env" ]; then . "$env"; break; fi
    done
fi
if [ -z "${QNX_HOST:-}" ]; then
    echo "error: QNX environment not found; source qnxsdp-env.sh first" >&2
    exit 2
fi
echo "== QNX SDP: $QNX_HOST"
echo "== target:  $QNX_TARGET"

# --- build the test binary with qcc --------------------------------------------
echo "== building runt_test with qcc"
make -C "$HERE" clean
make -C "$HERE" CC="${QNX_HOST}/usr/bin/qcc"

# --- create a fresh QEMU image directory --------------------------------------
echo "== staging QEMU image in $BUILD"
rm -rf "$BUILD"
mkdir -p "$BUILD"
cd "$BUILD"

# First build: produce the baseline IFS and data disk for x86_64 QEMU.
mkqnximage --type=qemu --arch=x86_64 --data-size=200 --ssh-ident=none

# Put the test binary into the IFS so it is available at boot. We add a /runt
# directory and copy the compiled binary into it via the IFS build file.
mkdir -p output/build/runtdir
cp "$HERE/runt_test" output/build/runtdir/runt_test
cat >> output/build/ifs.build <<'RUNT_IFS'

#############################################
### runt test binary
#############################################
[uid=0 gid=0 dperms=755 type=dir] /runt
[uid=0 gid=0 perms=755] /runt/runt_test=output/build/runtdir/runt_test
RUNT_IFS

# Hook the runner into the IFS startup script so its TAP reaches the console.
# If RUNT_DEMO_FAIL is set in the host environment, forward it into the guest
# so the deliberate-failure test runs instead of being skipped.
DEMO_LINE=""
if [ -n "${RUNT_DEMO_FAIL:-}" ]; then
    DEMO_LINE="export RUNT_DEMO_FAIL=${RUNT_DEMO_FAIL}"
fi
cat >> output/build/startup.sh <<RUNT_STARTUP

# --- runt: execute the QNX test suite and print TAP to the console ------------
${DEMO_LINE}
echo "== runt starting =="
if [ -x /runt/runt_test ]; then
    /runt/runt_test
    echo "== runt exit: \$? =="
else
    echo "== runt: binary missing =="
fi
RUNT_STARTUP

# Rebuild all partitions with our additions.
mkqnximage --type=qemu --arch=x86_64 --data-size=200 --ssh-ident=none --build=all

# --- boot QNX in QEMU and capture the serial console ---------------------------
echo "== booting QNX 8.0 in QEMU (headless)"
LOG="$BUILD/qemu-serial.log"
timeout 120 qemu-system-x86_64 \
    -nographic \
    -m 1024 \
    -smp 2 \
    --cpu max \
    -kernel output/ifs.bin \
    -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
    -serial mon:stdio >"$LOG" 2>&1 || true

# --- extract and classify the result ------------------------------------------
CLEAN="$(sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g' "$LOG")"
echo "== runt output =="
printf '%s\n' "$CLEAN" | sed -n '/== runt starting ==/,/== runt exit/p'

STATUS=2
if printf '%s\n' "$CLEAN" | grep -qE '^not ok [0-9]+ -'; then
    echo "RESULT: FAIL"
    STATUS=1
elif printf '%s\n' "$CLEAN" | grep -qE '^ok [0-9]+ -'; then
    echo "RESULT: PASS"
    STATUS=0
else
    echo "RESULT: UNKNOWN (no TAP lines seen)"
    STATUS=2
fi

# Save the clean log next to the project for reference, then clean up.
printf '%s\n' "$CLEAN" > "$HERE/qemu/last-run.log"
if [ "$KEEP" = 1 ]; then
    echo "kept build directory: $BUILD"
else
    rm -rf "$BUILD"
fi

exit $STATUS
