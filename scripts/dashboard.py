"""Loopback-only UI for the same executor as `runt workflow` (stdlib only)."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from threading import Lock, Thread
from urllib.parse import urlsplit

from .workflow import ROOT, CTest, check_target, execute, integer, keys, parse_json, run_logged, validate_plan
from .run_compare import compare

ASSETS = ROOT / 'web'
SLUG = r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}'
IDENT = r'[A-Za-z_][A-Za-z0-9_]*'


class Conflict(ValueError):
    pass


def contained(root, relative):
    path = root / relative
    if path.resolve() != path or root not in path.parents:
        raise ValueError('invalid path')
    return path


class Dashboard:
    def __init__(self, workflows, out, host_binary=None, qnx_binary=None, ctest=None):
        self.plans, self.out = workflows.resolve(), out.resolve()
        for directory in (self.plans, self.out):
            directory.mkdir(parents=True, exist_ok=True)
        self.binary = {'host': host_binary, 'qemu': qnx_binary}
        self.ctest = ctest
        for target, path in self.binary.items():
            if path:
                if not path.is_file():
                    raise ValueError(f'{target} binary not found: {path}')
                self.binary[target] = path.resolve()
        sdk = (os.environ.get('QNX_HOST') or (Path.home()/'qnx800/qnxsdp-env.sh').is_file()
               or Path('/opt/qnx800/qnxsdp-env.sh').is_file())
        self.qnx = bool(sys.platform.startswith('linux') and sdk and shutil.which('qemu-system-x86_64'))
        self.runs, self.catalog = {}, {}
        self.lock, self.executor = Lock(), Lock()
        # Completed runs survive restarts for comparison. Enable an immediate
        # rerun only when the current launch configuration matches its origin.
        for folder in sorted(self.out.glob('run-*'), key=lambda p:p.stat().st_mtime if not p.is_symlink() else 0):
            if folder.is_symlink() or not re.fullmatch(r'run-[A-Za-z0-9_-]+',folder.name): continue
            try:
                if not contained(self.out,f'{folder.name}/plan.json').is_file(): continue
                summary = json.loads(contained(self.out,f'{folder.name}/summary.json').read_bytes())
                target = summary['target']
                if target not in self.binary or summary['status'] not in ('passed','failed','error'): continue
                meta = contained(self.out,f'{folder.name}/dashboard.json')
                self.runs[folder.name] = dict(id=folder.name,name=summary['workflow'],target=target,
                    status=summary['status'],stages=[],error=None,can_replay=meta.is_file() and
                    json.loads(meta.read_bytes())==self.origin(target, summary['stages']))
            except (OSError,KeyError,ValueError,TypeError): continue

    def origin(self,target,stages):
        uses_ctest = any(s.get('runner')=='ctest' for s in stages)
        return dict(target=target,binary=str(self.binary[target] or ROOT/('build/runt-host' if target=='host' else 'build/runt-qnx')),
                    ctest=self.ctest.cmd if uses_ctest and self.ctest else None)

    def config(self):
        files = sorted(p.stem for p in self.plans.glob('*.json') if p.is_file() and not p.is_symlink()
                       and re.fullmatch(SLUG, p.stem))
        with self.lock:
            recent = [dict(id=k, name=v['name'], status=v['status']) for k, v in reversed(self.runs.items())]
        return dict(workflows=files, qemu=self.qnx, runs=recent, ctest=bool(self.ctest))

    def plan_path(self, slug):
        if not isinstance(slug, str) or not re.fullmatch(SLUG, slug):
            raise ValueError('filename: use 1–64 letters, digits, underscores or hyphens, starting with a letter or digit')
        return contained(self.plans, slug + '.json')

    def load(self, slug):
        data = self.plan_path(slug).read_bytes()
        plan = parse_json(data.decode('utf-8'))
        validate_plan(plan)
        return dict(plan=plan, revision=hashlib.sha256(data).hexdigest())

    def save(self, data):
        keys(data, ('slug', 'plan', 'revision'), 'save')
        path = self.plan_path(data.get('slug'))
        plan = data.get('plan')
        validate_plan(plan)
        with self.lock:
            current = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
            if current != data.get('revision'):
                raise Conflict('File already exists or changed since opening. Reload it or use a new filename.')
            with tempfile.NamedTemporaryFile(dir=self.plans, mode='w', delete=False, encoding='utf-8') as f:
                json.dump(plan, f, indent=2)
                f.write('\n')
            os.replace(f.name, path)
            return self.load(data['slug'])

    def target(self, data):
        target = data.get('target')
        if target not in ('host', 'qemu'):
            raise ValueError('choose host or qemu')
        if target == 'qemu' and not self.qnx:
            raise ValueError('QNX needs a Linux build host with SDP 8.0 and QEMU')
        return target

    def reserve(self):
        if not self.executor.acquire(blocking=False):
            raise Conflict('Runner is busy. Wait for the current run or discovery to finish.')

    def discover(self, data):
        keys(data, ('target','runner'), 'discover')
        target = self.target(data)
        runner = data.get('runner', 'runt')
        if runner not in ('runt','ctest'): raise ValueError('unknown runner')
        self.reserve()
        try:
            if runner == 'ctest':
                if target != 'host' or not self.ctest: raise ValueError('CTest needs a configured host build tree')
                cases = self.ctest.discover()
                self.catalog[target,runner] = cases
                return cases
            binary = self.binary[target]
            with tempfile.TemporaryDirectory(dir=self.out) as tmp:
                log = Path(tmp)/'discovery.log'
                env = dict(os.environ, RUNT_SERIAL_LOG=str(Path(tmp)/'serial.log'))
                commands = []
                if target == 'host':
                    if not binary:
                        commands.append(['make', '-C', str(ROOT), 'CC=cc', 'build/runt-host'])
                    commands.append([str(binary or ROOT/'build/runt-host'), '--list-cases'])
                else:
                    commands.append([str(ROOT/'scripts/run_qemu.sh'), *([f'--binary={binary}'] if binary else []), '--list-cases'])
                for cmd in commands:
                    if run_logged(cmd, log, 300, env):
                        raise ValueError('Discovery failed: ' + log.read_text(errors='replace')[-1500:])
                cases = []
                for line in log.read_text(errors='replace').splitlines():
                    if line.startswith('runt-case\t'):
                        _, kind, name, source = line.split('\t', 3)
                        if not all(re.fullmatch(IDENT, value) for value in (kind, name)):
                            raise ValueError('invalid test registration')
                        cases.append(dict(type=kind, name=name, source=source))
                if not cases:
                    raise ValueError('no tests discovered; link your binary with the current runt version')
                self.catalog[target,runner] = cases
                return cases
        finally:
            self.executor.release()

    def start(self, data):
        keys(data, ('target', 'workflow', 'tests', 'stress_repeat'), 'run')
        target = self.target(data)
        if ('workflow' in data) == ('tests' in data):
            raise ValueError('select one workflow or individual tests')
        if 'workflow' in data:
            plan = self.load(data['workflow'])['plan']
        else:
            cases = self.catalog.get((target,'runt'), []) + self.catalog.get((target,'ctest'), [])
            chosen = data['tests']
            if not isinstance(chosen, list) or not 1 <= len(chosen) <= 100:
                raise ValueError('choose 1–100 discovered tests')
            stages = []
            for idx, case in enumerate(chosen):
                if case not in cases or case in chosen[:idx]:
                    raise ValueError('select distinct cases from the current discovery list')
                selector = (dict(runner='ctest',test=case['name']) if case.get('runner')=='ctest' else
                            dict(type=case['type'],match=case['name'],source=case['source']))
                stages.append(dict(id=f'test-{len(stages)+1}', needs=[], **selector))
            plan = dict(name='Selected tests', version=1, stages=stages)
        if 'stress_repeat' in data:
            repeat = integer(data['stress_repeat'], 1, 10000, 'stress iterations')
            for stage in plan['stages']:
                if stage.get('type') == 'stress':
                    stage['repeat'] = repeat
        return self.launch(plan, target)

    def launch(self, plan, target):
        plan = validate_plan(plan)
        check_target(plan, target, self.ctest)
        self.reserve()
        try:
            folder = Path(tempfile.mkdtemp(prefix='run-', dir=self.out))
            (folder/'plan.json').write_text(json.dumps(plan, indent=2)+'\n')
            (folder/'dashboard.json').write_text(json.dumps(self.origin(target,plan['stages'])))
            state = dict(id=folder.name, name=plan['name'], target=target, status='pending',can_replay=True,
                         stages=[dict(id=s['id'], status='pending', cases=[]) for s in plan['stages']])
            with self.lock:
                self.runs[folder.name] = state
            # Non-daemon: a normal Ctrl-C lets the active worker finish its reports.
            Thread(target=self.worker, args=(folder, plan, target, state), daemon=False).start()
        except BaseException:
            self.executor.release()
            raise
        return dict(id=folder.name)

    def worker(self, folder, plan, target, state):
        def notify(phase, stage):
            with self.lock:
                state['status'] = phase
                if stage is not None:
                    i = next(i for i, s in enumerate(state['stages']) if s['id'] == stage['id'])
                    state['stages'][i] = stage
        result, error = 'error', 'worker interrupted'
        try:
            rc = execute(plan, target, self.binary[target], folder, notify, self.ctest)
            result = ('passed', 'failed', 'error')[rc]
            error = None
        except Exception as e:
            result, error = 'error', str(e)
        finally:
            with self.lock:
                state.update(status=result, error=error, stages=[])
                self.executor.release()

    def status(self, run):
        with self.lock:
            if run not in self.runs:
                raise FileNotFoundError('run not found in this session')
            state = dict(self.runs[run], stages=list(self.runs[run]['stages']))
        if state['status'] in ('passed', 'failed', 'error') and not state['error']:
            state['report'] = json.loads(contained(self.out, f'{run}/summary.json').read_bytes())
            state['stages'] = state['report'].pop('stages')
        elif state['status'] in ('building', 'running'):
            active = next((s['id'] for s in state['stages'] if s['status'] == 'running'), None)
            if active or state['status'] == 'building':
                log = f'stages/{active}/run.log' if active else 'build.log'
                try:
                    with self.artifact(run, log).open('rb') as f:
                        f.seek(max(0, os.fstat(f.fileno()).st_size - 3500))
                        state['tail'] = f.read(3500).decode('utf-8', 'replace')
                except FileNotFoundError:
                    pass
        return state

    def failed_case(self, run, data):
        original = self.status(run)
        if 'report' not in original:
            raise Conflict('wait for the completed case report')
        stage = next((s for s in original['stages'] if s['id'] == data.get('stage')), None)
        if not stage:
            raise ValueError('unknown stage')
        case = stage['cases'][integer(data.get('case'), 0, len(stage['cases'])-1, 'recorded case')]
        if case['status'] not in ('failure', 'error'):
            raise ValueError('select a failed test execution')
        if stage.get('runner') == 'ctest':
            spec = dict(runner='ctest', test=case['name'], budget_s=stage['budget_s'])
            title = f"Rerun {case['name']}"
        else:
            if not re.fullmatch(IDENT, case['name']): raise ValueError('invalid recorded native case name')
            spec = dict(type=case['type'], match=case['name'], source=case['source'],
                        seed=case['seed'], timeout_ms=stage['timeout_ms'], budget_s=stage['budget_s'])
            title = f"Replay {case['name']} · seed {case['seed']}"
        return spec, title, original['target']

    def replay(self, run, data):
        keys(data, ('stage', 'case'), 'replay')
        if run in self.runs and not self.runs[run]['can_replay']:
            raise Conflict('this archived run has a different or unknown runner configuration')
        spec, title, target = self.failed_case(run,data)
        return self.launch(dict(version=1,name=title,stages=[dict(id='replay',**spec)]),self.target(dict(target=target)))

    def save_case(self, run, data):
        keys(data, ('stage','case','workflow'), 'save regression')
        spec, _, _ = self.failed_case(run,data)
        slug = data.get('workflow'); self.plan_path(slug)
        try:
            saved = self.load(slug)
        except FileNotFoundError:
            saved = dict(plan=dict(version=1,name=slug,stages=[]),revision=None)
        plan = saved['plan']; stages = plan['stages']; existing = {s['id'] for s in stages}
        n = 1
        while f'regression-{n}' in existing: n += 1
        stage = dict(id=f'regression-{n}', needs=[], **spec)
        def signature(s): return {k:v for k,v in s.items() if k!='id'}
        new = validate_plan(dict(version=1,name='comparison',stages=[stage]))['stages'][0]
        for s in validate_plan(plan)['stages'] if stages else []:
            if signature(s)==signature(new):
                return dict(workflow=slug,stage=s['id'],added=False)
        stages.append(stage)
        self.save(dict(slug=slug,plan=plan,revision=saved['revision']))
        return dict(workflow=slug,stage=stage['id'],added=True)

    def compare(self, baseline, candidate):
        def report(run):
            data = self.status(run)
            if 'report' not in data: raise Conflict('select completed runs with reports')
            return dict(data['report'],stages=data['stages'])
        return compare(report(baseline),report(candidate))

    def artifact(self, run, name):
        if run not in self.runs or not re.fullmatch(
                r'index\.html|summary\.json|plan\.json|junit\.xml|build\.log|stages/[A-Za-z][A-Za-z0-9_-]{0,63}/(?:run\.log|serial\.log|junit\.xml)', name):
            raise FileNotFoundError('unknown artifact')
        return contained(self.out, f'{run}/{name}')


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, mime):
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self, post):
        host = self.headers.get('Host', '')
        if not re.fullmatch(r'(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?', host):
            raise PermissionError('loopback host required')
        parts = urlsplit(self.path).path.strip('/').split('/')
        app = self.server.app
        if post:
            if (self.headers.get('Origin') not in (None, 'http://' + host) or
                    self.headers.get('X-Runt-Dashboard') != '1' or self.headers.get_content_type() != 'application/json'):
                raise PermissionError('same-origin dashboard request required')
            length = integer(int(self.headers.get('Content-Length', '0')), 1, 256*1024, 'body length')
            data = parse_json(self.rfile.read(length).decode('utf-8'))
            if parts == ['api','workflows']: return app.save(data)
            if parts == ['api','discover']: return app.discover(data)
            if parts == ['api','runs']: return app.start(data)
            if len(parts) == 4 and parts[:2] == ['api','runs'] and parts[3] == 'replay':
                return app.replay(parts[2], data)
            if len(parts) == 4 and parts[:2] == ['api','runs'] and parts[3] == 'regression':
                return app.save_case(parts[2], data)
        else:
            if parts == ['api','config']: return app.config()
            if len(parts)==4 and parts[:2]==['api','compare']: return app.compare(*parts[2:])
            if len(parts) == 3 and parts[:2] == ['api','workflows']: return app.load(parts[2])
            if len(parts) == 3 and parts[:2] == ['api','runs']: return app.status(parts[2])
            if len(parts) >= 3 and parts[0] == 'artifacts':
                path = app.artifact(parts[1], '/'.join(parts[2:]))
            elif parts in ([''], ['dashboard.js'], ['dashboard.css']):
                path = ASSETS / (parts[0] or 'index.html')
            else:
                raise FileNotFoundError('unknown page')
            mime = {'.html':'text/html', '.js':'text/javascript', '.css':'text/css', '.json':'application/json', '.xml':'application/xml'}.get(path.suffix, 'text/plain')
            self.reply(200, path.read_bytes(), mime + '; charset=utf-8')
            return
        raise FileNotFoundError('unknown route')

    def handle_request(self, post):
        try:
            data = self.dispatch(post)
            if data is None: return
            code = 200
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            code = (403 if isinstance(e, PermissionError) else 404 if isinstance(e, FileNotFoundError) else
                    409 if isinstance(e, Conflict) else 400 if isinstance(e, (ValueError, RecursionError)) else 500)
            data = dict(error=str(e))
        self.reply(code, json.dumps(data).encode(), 'application/json')

    def do_GET(self): self.handle_request(False)
    def do_POST(self): self.handle_request(True)


def serve(args):
    adapter = CTest(args.ctest_build, args.ctest_config) if args.ctest_build else None
    app = Dashboard(args.workflows, args.out, args.host_binary, args.qnx_binary, adapter)
    with ThreadingHTTPServer(('127.0.0.1', integer(args.port, 0, 65535, 'port')), Handler) as http:
        http.app = app
        print(f'runt dashboard: http://127.0.0.1:{http.server_port}/', flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
