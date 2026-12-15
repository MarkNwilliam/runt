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
KEEP=0
BUILD_ONLY=0
REPORT=""
BINARY=""
ARGS=()
for arg in "$@"; do
    case "$arg" in
        --keep) KEEP=1 ;;
        --build-only) BUILD_ONLY=1 ;;
        --list|--list-types|--list-cases|--source=?*|--match=?*|--timeout-ms=?*|--type=?*|--repeat=?*|--seed=?*) ARGS+=("$arg") ;;
        --binary=?*) BINARY="${arg#*=}"; [[ "$BINARY" = /* ]] || BINARY="$PWD/$BINARY" ;;
        --junit=?*) REPORT="${arg#*=}"
            [[ "$REPORT" = /* ]] || REPORT="$PWD/$REPORT"
            ARGS+=(--junit=/tmp/runt-junit.xml) ;;
        *) echo "usage: $0 [--binary=QNX_ELF] [--keep] [--list] [--type=TYPE] [--match=GLOB] [--timeout-ms=N] [--repeat=N] [--seed=N] [--junit=HOST_PATH]" >&2; exit 2 ;;
    esac
done
trap 'exit 2' ERR

# --- locate the QNX environment ------------------------------------------------
if [ -z "${QNX_HOST:-}" ]; then
    for env in "$HOME"/qnx800/qnxsdp-env.sh /opt/qnx800/qnxsdp-env.sh; do
        if [ -f "$env" ]; then set +u; . "$env"; set -u; break; fi
    done
fi
if [ -z "${QNX_HOST:-}" ]; then
    echo "error: QNX environment not found; source qnxsdp-env.sh first" >&2
    exit 2
fi
echo "== QNX SDP: $QNX_HOST"
echo "== target:  $QNX_TARGET"

# --- build the test binary with qcc --------------------------------------------
if [ -z "$BINARY" ]; then
    echo "== building runt_test with qcc"
    make -C "$HERE" CC="${QNX_HOST}/usr/bin/qcc" build/runt-qnx
    BINARY="$HERE/build/runt-qnx"
elif [ ! -f "$BINARY" ]; then
    echo "runt: missing QNX test binary: $BINARY" >&2; exit 2
fi
if [ "$BUILD_ONLY" = 1 ]; then exit 0; fi

# --- create a fresh QEMU image directory --------------------------------------
BASE="${RUNT_QEMU_DIR:-$HERE/qemu/build}"
mkdir -p "$BASE"
BUILD=$(mktemp -d "$(cd "$BASE" && pwd)/run.XXXXXXXX")
if [ "$KEEP" = 0 ]; then trap 'rm -rf -- "$BUILD"' EXIT; fi
echo "== staging QEMU image in $BUILD"
cd "$BUILD"

# First build: produce the baseline IFS and data disk for x86_64 QEMU.
mkqnximage --type=qemu --arch=x86_64 --data-size=200 --ssh-ident=none

# Put the test binary into the IFS so it is available at boot. We add a /runt
# directory and copy the compiled binary into it via the IFS build file.
mkdir -p output/build/runtdir
cp "$BINARY" output/build/runtdir/runt_test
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
python3 - "$REPORT" "${ARGS[@]}" >> output/build/startup.sh <<'PY'
import os, shlex, sys
print('\necho "== runt starting =="\nuname -a')
for name in ('RUNT_DEMO_FAIL', 'RUNT_DEMO_FAULTS'):
    if os.environ.get(name) == '1':
        print('export ' + name + '=1')
print('/runt/runt_test', *(shlex.quote(arg) for arg in sys.argv[2:]))
print('rc=$?')
if sys.argv[1]:
    print('echo "== runt junit =="\ncat /tmp/runt-junit.xml\necho "== runt end junit =="')
print('echo "== runt exit: $rc =="')
PY

# Rebuild all partitions with our additions.
mkqnximage --type=qemu --arch=x86_64 --data-size=200 --ssh-ident=none --build=all

# --- boot QNX in QEMU and capture the serial console ---------------------------
echo "== booting QNX 8.0 in QEMU (headless)"
python3 "$HERE/scripts/console.py" "${RUNT_SERIAL_LOG:-$HERE/qemu/last-run.log}" "$REPORT" || exit $?
