"""Collect one QNX boot; only a guest exit record can complete a run."""
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


def capture(log, report):
    limit = int(os.environ.get('RUNT_BOOT_TIMEOUT_S', '120'))
    if limit <= 0:
        raise ValueError('RUNT_BOOT_TIMEOUT_S must be positive')
    cmd = ['qemu-system-x86_64', '-nographic', '-m', '1024', '-smp', '2', '-cpu', 'max',
           '-kernel', 'output/ifs.bin', '-drive', 'file=output/disk-qemu.vmdk,if=ide,id=drv0',
           '-serial', 'mon:stdio']
    deadline = time.monotonic() + limit
    started = in_xml = False
    code = None
    xml = bytearray()
    pending = b''
    with log.open('wb') as serial, subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as vm, selectors.DefaultSelector() as sel:
        try:
            sel.register(vm.stdout, selectors.EVENT_READ)
            while code is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not sel.select(remaining):
                    break
                chunk = os.read(vm.stdout.fileno(), 8192)
                if not chunk:
                    break
                lines = (pending + chunk).split(b'\n')
                pending = lines.pop()
                for raw in lines:
                    line = raw.rstrip(b'\r')
                    # Keep the evidence readable in source control (BIOS escape
                    # codes and CRLF are normal on the emulated serial port).
                    clean = re.sub(rb'\x1b(?:\[[0-9;?]*[A-Za-z]|c)|[\x00-\x08\x0b-\x1f\x7f]', b'', line)
                    serial.write(clean.rstrip() + b'\n')
                    if line == b'== runt starting ==':
                        started = True
                    if not started:
                        continue
                    if line == b'== runt junit ==':
                        in_xml = True
                    elif line == b'== runt end junit ==':
                        in_xml = False
                    elif in_xml:
                        xml.extend(line + b'\n')
                    else:
                        print(line.decode('utf-8', 'replace'), flush=True)
                        match = re.fullmatch(rb'== runt exit: (\d+) ==', line)
                        if match:
                            code = int(match[1]); break
        finally:
            if pending:
                serial.write(pending.rstrip() + b'\n')
            vm.terminate()
            try:
                vm.wait(timeout=3)
            except subprocess.TimeoutExpired:
                vm.kill()
    if code not in (0, 1):
        raise ValueError(f'guest did not complete successfully (status={code}); see {log}')
    if report:
        ET.fromstring(xml)  # Never publish a truncated XML artifact.
        Path(report).write_bytes(xml)
    print('RESULT:', 'FAIL' if code else 'PASS')
    return code


if __name__ == '__main__':
    try:
        sys.exit(capture(Path(sys.argv[1]), sys.argv[2]))
    except (OSError, ValueError, ET.ParseError) as error:
        print(f'runt: {error}', file=sys.stderr)
        sys.exit(2)
