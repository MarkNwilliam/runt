"""Integration contract: check exit codes, TAP and the XML as a CI consumer."""
import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def run(*args, rc=0, faults=False, binary='./runt_test'):
    env = dict(os.environ, RUNT_DEMO_FAIL=str(int(faults)), RUNT_DEMO_FAULTS=str(int(faults)))
    p = subprocess.run([binary, *args], env=env, capture_output=True, text=True, timeout=10)
    assert p.returncode == rc, (p.returncode, p.stdout, p.stderr)
    return p.stdout


with tempfile.TemporaryDirectory() as tmp:
    report = Path(tmp) / 'report.xml'
    junit = '--junit=' + str(report)
    names = run('--list', '--match=isolation_*', faults=True).splitlines()
    assert names == ['isolation_signal', 'isolation_hang', 'isolation_early_exit', 'isolation_next_test_runs']
    tap = run('--match=isolation_*', junit)
    root = ET.parse(report).getroot()
    assert '1..4\n' in tap and root.get('skipped') == '3' and root.get('errors') == '0'
    assert [t.get('name') for t in root] == names and len(root.findall('.//skipped')) == 3

    tap = run('--timeout-ms=100', junit, rc=1, faults=True)
    root = ET.parse(report).getroot()
    assert root.get('failures') == '1' and root.get('errors') == '3'
    assert {e.get('type') for e in root.findall('.//error')} == {'crash', 'timeout', 'early-exit'}
    assert root.find("testcase[@name='isolation_next_test_runs']/*") is None
    assert any(line.startswith('ok ') and line.endswith(' - isolation_next_test_runs') for line in tap.splitlines())
    assert float(root.find("testcase[@name='isolation_hang']").get('time')) >= 0.1

    run(junit, binary='./runt_check_cases', rc=1)
    errors = {t.get('name'): t.find('failure').get('message') for t in ET.parse(report).getroot() if t.find('failure') is not None}
    assert 'byte 2 differs' in errors['mismatched_bytes'] and 'index 1' in errors['mismatched_elements']
    assert 'not within' in errors['nan_is_not_near'] and '<&"\n\ufffd' in errors['xml_diagnostic']
    for opts in [('--match=absent',), ('--timeout-ms=-1',), ('--timeout-ms=100x',),
                 ('--timeout-ms=0',), ('--unknown',), ('--list', junit), ('--junit=' + tmp,)]:
        run(*opts, rc=2)
    for mode,rc in [('pass',0),('skip',0),('setup-failure',1),('body-failure',1),('teardown-failure',1),('both-fail',1)]:
        p=subprocess.run(['./runt_check_cases','--match=fixture_lifecycle','--repeat=2',junit],text=True,capture_output=True,
                         env=dict(os.environ,RUNT_FIXTURE_MODE=mode),timeout=10)
        calls=['fixture:setup']+([] if mode=='setup-failure' else ['fixture:body'])+['fixture:teardown']
        assert p.returncode==rc and p.stderr.splitlines()==calls*2, (mode,p.stderr)
        root=ET.parse(report).getroot(); assert root.get('skipped')==('2' if mode=='skip' else '0')
        if mode=='both-fail': assert 'body-failure' in root.find('.//failure').get('message')
print('CLI, watchdog, crash recovery and JUnit integration checks passed.')
