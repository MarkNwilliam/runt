"""Real CTest output, gate decisions, exact reruns, and archived comparisons."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.etree.ElementTree import parse

ROOT=Path(__file__).resolve().parents[1]


def configure(build, red=False):
    subprocess.run(['cmake','-S',str(ROOT/'tests/ctest-project'),'-B',str(build),
                    '-DFAIL_CONTRACT='+('ON' if red else 'OFF')],check=True,capture_output=True)


def planfile(path):
    path.write_text(json.dumps(dict(version=1,name='CTest gate',stages=[dict(id='contract',runner='ctest'),
                        dict(id='next',runner='ctest',test='contractXa1')])))


def check(tmp):
    build=tmp/'build'; plan=tmp/'plan.json'; planfile(plan)
    def run(rc,*args):
        p=subprocess.run([str(ROOT/'runt'),'workflow',str(plan),'--out',str(tmp),'--ctest-build',str(build),*args],
                         capture_output=True,text=True,timeout=60)
        assert p.returncode==rc,(p.stdout,p.stderr)
        return Path(p.stdout.splitlines()[0].removeprefix('Artifacts: ')) if p.stdout else None
    configure(build); green=run(0); assert not (green/'build.log').exists()
    configure(build,True); red=run(1)
    report=json.loads((red/'summary.json').read_text()); assert report['stages'][1]['status']=='skipped'
    assert report['totals']['failure']==1 and report['totals']['skipped']==1
    assert all(c['seed'] is None for c in report['stages'][0]['cases'])
    xml=parse(red/'junit.xml'); assert xml.find('.//testcase[@runt-seed]') is None
    diff=json.loads(subprocess.check_output([str(ROOT/'runt'),'compare',str(green/'summary.json'),str(red),'--json']))
    assert [c['name'] for c in diff['cases'] if c['change']=='regression']==['contract.a[1]+']
    assert 'contract=failed' in diff['stages'][1]['after_reason']
    for field in [dict(test='contract.a[1]+'),dict(test='absent'),dict(test='disabled'),dict(seed=1)]:
        plan.write_text(json.dumps(dict(version=1,name='selection',stages=[dict(id='one',runner='ctest',**field)])))
        path=run(1 if field.get('test')=='contract.a[1]+' else 2)
        if field.get('test')=='contract.a[1]+':
            assert json.loads((path/'summary.json').read_text())['totals']['executions']==1
    planfile(plan); assert run(2,'--target','qemu') is None


if __name__=='__main__':
    if not shutil.which('cmake') or not shutil.which('ctest'):
        print('Skipped optional CTest integration check: install CMake/CTest 3.21+.')
    else:
        with tempfile.TemporaryDirectory() as tmp: check(Path(tmp))
        print('CTest and report comparison checks passed.')
