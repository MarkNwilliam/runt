"""HTTP contract against a real runner, using only temporary plan and report directories."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def service(work, *options):
    cmd = [str(ROOT/'runt'), 'dashboard', '--workflows', str(work/'plans'), '--out', str(work/'out'),
           '--port', '0', *options]
    with (work/'service.log').open('w+') as log, subprocess.Popen(cmd, stdout=log, stderr=log,
            env=dict(os.environ, PYTHONUNBUFFERED='1')) as proc:
        try:
            for _ in range(100):
                first = (work/'service.log').read_text().splitlines()
                if first and first[0].startswith('runt dashboard: '): break
                if proc.poll() is not None: raise AssertionError(first)
                time.sleep(.05)
            else: raise AssertionError('dashboard did not start')
            yield first[0].split()[-1].rstrip('/')
        finally:
            proc.terminate()
            proc.wait(timeout=5)


def check(base):
    def request(path, data=None, expect=200, **headers):
        req = Request(base+path, None if data is None else json.dumps(data).encode(), headers={
            'Content-Type':'application/json', 'X-Runt-Dashboard':'1', **headers})
        try: r = urlopen(req, timeout=5)
        except HTTPError as e: r = e
        with r:
            raw = r.read()
            assert r.status == expect, (path, r.status, raw[:300])
            return json.loads(raw) if r.headers.get_content_type() == 'application/json' else raw

    def finish(run):
        for _ in range(120):
            state = request('/api/runs/' + run)
            if state['status'] in ('passed','failed','error'): return state
            time.sleep(.05)
        raise AssertionError('run did not finish')

    config = request('/api/config')
    request('/api/config', expect=403, Host='example.invalid')
    plan = dict(version=1, name='Seed probe', stages=[dict(id='load',type='stress',repeat=3,seed=0),
                dict(id='cleanup',when='failure',type='stress',seed=42)])
    save = dict(slug='probe',plan=plan,revision=None)
    request('/api/workflows', save, 403, Origin='https://example.invalid')
    request('/api/workflows', save, 403, **{'X-Runt-Dashboard':''})
    request('/api/workflows', dict(save,slug='../bad'), 400)
    request('/api/workflows', dict(save,slug='symlink'), 400)
    loaded = request('/api/workflows', save)
    assert loaded['plan'] == plan and request('/api/workflows/probe') == loaded
    request('/api/workflows', save, 409)
    if not config['qemu']:
        request('/api/runs', dict(workflow='probe',target='qemu'), 400)
    run = request('/api/runs', dict(workflow='probe',target='host'))['id']
    state = finish(run)
    assert state['status']=='failed' and [s['status'] for s in state['stages']]==['failed','passed']
    failed = state['stages'][0]['cases'][1]
    assert (failed['seed'],failed['iteration'],failed['status']) == (1,2,'failure')
    request(f'/api/runs/{run}/replay', dict(stage='load',case=0), 400)
    replay = request(f'/api/runs/{run}/replay', dict(stage='load',case=1))['id']
    one = finish(replay)
    assert one['report']['totals']['executions']==1 and one['status']=='failed'
    actual = one['stages'][0]['cases'][0]
    assert all(actual[k]==failed[k] for k in ('name','type','source','message','seed'))
    assert actual['iteration']==1 and request(f'/artifacts/{replay}/plan.json')['stages'][0]['repeat']==1
    assert failed['name'].encode() in request(f'/artifacts/{run}/stages/load/run.log')
    request(f'/artifacts/{run}/../../workflows/release.json', expect=404)
    catalog = request('/api/discover', dict(target='host'))
    case = next(c for c in catalog if c['name']=='replayable_input')
    request('/api/runs', dict(target='host',tests=[dict(case,source='wrong')]),400)
    run = request('/api/runs', dict(target='host',tests=[case],stress_repeat=2))['id']
    assert [c['seed'] for c in finish(run)['stages'][0]['cases']] == [1,2]


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        w = Path(tmp)
        (w/'plans').mkdir(); (w/'plans/symlink.json').symlink_to(w/'outside.json')
        with service(w,'--host-binary',str(ROOT/'runt_check_cases')) as url: check(url)
    print('Dashboard checks passed: plan persistence, access boundaries, target discovery, results and exact seed replay.')
