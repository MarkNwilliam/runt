"""Exercise workflow branching and cross-check reports against a real runner."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET


def invoke(root, stages, expect, *extra, binary='./runt_check_cases'):
    plan = root/'plan.json'
    plan.write_text(json.dumps(dict(version=1, name='checks <&>', stages=stages)))
    result = subprocess.run(['./runt','workflow',str(plan),'--binary',binary,'--out',str(root),*extra],
                            env=dict(os.environ, RUNT_DEMO_FAIL='0', RUNT_DEMO_FAULTS='0'),
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == expect, (result.stdout, result.stderr)
    if '--dry-run' not in extra:
        folder = Path(result.stdout.split('Artifacts: ')[1].splitlines()[0])
        return folder, json.loads((folder/'summary.json').read_text())


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    plan = [dict(id='load',type='stress',repeat=3,seed=0),
            dict(id='gated',type='unit'),
            dict(id='diagnostics',type='stress',seed=42,needs=['load'],when='failure'),
            dict(id='final',type='stress',seed=43,needs=['gated'],when='always')]
    folder, report = invoke(root, plan, 1)
    assert [s['status'] for s in report['stages']] == ['failed','skipped','passed','passed']
    assert report['mixed_results'][0]['failing_seeds'] == [1]
    assert report['totals']['executions'] == 5 and report['by_type']['stress']['failure'] == 1
    failed = report['stages'][0]['cases'][1]
    assert (failed['iteration'],failed['seed'],failed['status']) == (2,1,'failure')
    xml = ET.parse(folder/'junit.xml').getroot()
    assert (xml.get('tests'), xml.get('failures'), xml.get('errors')) == ('5','1','0')
    assert len(xml.findall(".//testcase[@runt-iteration='2']/failure")) == 1
    page = (folder/'index.html').read_text()
    assert 'checks &lt;&amp;&gt;' in page and 'stages/load/run.log' in page

    _, replay = invoke(root, [dict(id='replay',type='stress',seed=failed['seed'])], 1)
    assert replay['stages'][0]['cases'][0]['message'] == failed['message']

    folder, broken = invoke(root, [dict(id='typo',type='not_registered'),
                                  dict(id='collect',when='failure',type='stress',seed=42)], 2)
    assert [s['status'] for s in broken['stages']] == ['error','passed']
    assert ET.parse(folder/'junit.xml').getroot().find(".//error[@type='workflow']") is not None

    _, empty = invoke(root,[dict(id='gate',match='isolation_hang'),dict(id='never',type='stress')],2,binary='./runt_test')
    assert empty['stages'][0]['cases'][0]['status'] == 'skipped' and empty['stages'][1]['status'] == 'skipped'

    invalid = [[dict(id='first',needs=['later']),dict(id='later')], [dict(id='x',repeat=0)],
               [dict(id='x'),dict(id='x')], [dict(id='x',when='sometimes')], [dict(id='x',timeot=1)]]
    before = set(root.glob('run-*'))
    for bad in invalid:
        invoke(root, bad, 2, '--dry-run')
    invoke(root, plan, 0, '--dry-run')
    assert set(root.glob('run-*')) == before

    # Both native CLI and workflow must wrap 32-bit iteration seeds identically.
    _, wrapped = invoke(root,[dict(id='wrap',type='stress',repeat=2,seed=2**32-1)],0)
    assert [c['seed'] for c in wrapped['stages'][0]['cases']] == [2**32-1,0]

    folder, green = invoke(root, json.loads(Path('workflows/release.json').read_text())['stages'],0,binary='./runt_test')
    assert green['by_type']['stress']['pass'] == 8 and green['stages'][-1]['status'] == 'skipped'
    assert set(subprocess.check_output(['./runt_test','--list-types'],text=True).splitlines()) == {'smoke','unit','integration','stress','system'}

print('Workflow checks passed: gates, reproducible stress failure, infrastructure errors, HTML/JSON/JUnit and plan validation.')
