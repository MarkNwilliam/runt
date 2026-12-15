"""Validate and execute declarative runt test workflows, on a host or in QNX."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

from .workflow_reports import read_cases, save_reports
from .ctest_adapter import CTest

ROOT = Path(__file__).resolve().parents[1]


def keys(obj, allowed, where):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError(f'{where}: expected an object with fields from {sorted(allowed)}')


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label}: expected an integer in {low}..{high}')
    return value


def parse_json(text):
    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError('duplicate JSON field')
        return obj

    return json.loads(text, object_pairs_hook=unique)


def read_plan(path):
    return validate_plan(parse_json(path.read_text(encoding='utf-8')))


def validate_plan(plan):
    plan = deepcopy(plan)  # resolving defaults must not change the editable document
    keys(plan, ('version', 'name', 'stages'), 'workflow')
    integer(plan.get('version'), 1, 1, 'version')
    if not isinstance(plan.get('name'), str) or not plan['name'].strip():
        raise ValueError('workflow name is required')
    stages = plan.get('stages')
    if not isinstance(stages, list) or not 1 <= len(stages) <= 100:
        raise ValueError('a workflow needs 1..100 stages')
    seen = []
    for s in stages:
        common = ('id', 'needs', 'when', 'runner', 'budget_s')
        foreign = isinstance(s, dict) and s.get('runner') == 'ctest'
        keys(s, common + (('test',) if foreign else ('type','match','source','repeat','seed','timeout_ms')), 'stage')
        if s.get('runner', 'runt') not in ('runt','ctest'): raise ValueError('unknown stage runner')
        name = s.get('id')
        if not isinstance(name, str) or not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,63}', name) or name in seen:
            raise ValueError(f'invalid or duplicate stage id: {name!r}')
        deps = s.setdefault('needs', seen[-1:])
        if (not isinstance(deps, list) or any(not isinstance(d, str) or d not in seen for d in deps)
                or len(deps) != len(set(deps))):
            raise ValueError(f'{name}: needs must name distinct earlier stages')
        if s.setdefault('when', 'success') not in ('success', 'failure', 'always'):
            raise ValueError(f'{name}: unknown when condition')
        if s['when'] == 'failure' and not deps:
            raise ValueError(f'{name}: a failure branch needs a dependency')
        if foreign:
            if 'test' in s and (not isinstance(s['test'], str) or not s['test'] or re.search(r'[\x00-\x1f\x7f]',s['test'])):
                raise ValueError(f'{name}: expected an exact CTest name')
            integer(s.setdefault('budget_s',300), 1, 86400, f'{name}.budget_s')
            seen.append(name)
            continue
        if 'type' in s and (not isinstance(s['type'], str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', s['type'])):
            raise ValueError(f'{name}: invalid test type')
        s.setdefault('match', '*')
        for field in ('match', 'source'):
            if field in s and (not isinstance(s[field], str) or not s[field] or re.search(r'[\x00-\x1f\x7f]', s[field])):
                raise ValueError(f'{name}: {field} must be nonempty text without control characters')
        for field, default, low, high in [('repeat', 1, 1, 10000), ('seed', 1, 0, 2**32-1),
                                           ('timeout_ms', 5000, 1, 3600000), ('budget_s', 300, 1, 86400)]:
            integer(s.setdefault(field, default), low, high, f'{name}.{field}')
        seen.append(name)
    return plan


def run_logged(command, log, budget, env):
    with log.open('wb') as stream, subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True, env=env) as proc:
        try:
            return proc.wait(timeout=budget)
        except BaseException:
            # Includes the emulator, not just the shell that launched it.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise


def check_target(plan, target, ctest):
    if any(s.get('runner')=='ctest' for s in plan['stages']):
        if target != 'host': raise ValueError('CTest stages require the host target')
        if not ctest: raise ValueError('configure a CTest build tree with --ctest-build DIR')


def workflow(args):
    plan = read_plan(args.plan)
    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return 0
    binary = args.binary.resolve() if args.binary else None
    if binary and not binary.is_file():
        raise ValueError(f'test binary not found: {binary}')
    ctest = CTest(args.ctest_build, args.ctest_config) if args.ctest_build else None
    check_target(plan, args.target, ctest)
    args.out.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='run-', dir=args.out.resolve()))
    return execute(plan, args.target, binary, folder, ctest=ctest)


def execute(plan, target, binary, folder, notify=lambda phase, stage: None, ctest=None):
    """Run an already validated plan. A local observer may follow stage transitions."""
    print(f'Artifacts: {folder}', flush=True)
    summary = {'version': 1, 'workflow': plan['name'], 'target': target, 'stages': []}
    if not binary and any(s.get('runner') != 'ctest' for s in plan['stages']):
        notify('building', None)
        host = target == 'host'
        build = (['make', '-C', str(ROOT), 'CC=cc', 'build/runt-host'] if host else
                 [str(ROOT / 'scripts/run_qemu.sh'), '--build-only'])
        try:
            if run_logged(build, folder/'build.log', 300, os.environ):
                raise ValueError('build failed; see build.log')
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            summary['stages'].append(dict(id='build', status='error', log='build.log', cases=[], elapsed_s=0, reason=str(e)))
            summary.update(exit_code=2, status='error')
            save_reports(folder, summary)
            print(f'runt: {e}', file=sys.stderr)
            return 2
        binary = ROOT / 'build' / ('runt-host' if host else 'runt-qnx')
    done = {}
    for spec in plan['stages']:
        stage = dict(spec, status='skipped', cases=[], elapsed_s=0, reason='')
        summary['stages'].append(stage)
        needs = [done[d] for d in spec['needs']]
        run = (spec['when'] == 'always' or (spec['when'] == 'success' and all(d == 'passed' for d in needs))
               or (spec['when'] == 'failure' and any(d in ('failed', 'error') for d in needs)))
        if not run:
            stage['reason'] = f"{spec['when']} condition not met: " + ', '.join(f'{d}={done[d]}' for d in spec['needs'])
        else:
            notify('running', dict(spec, status='running', cases=[], reason=''))
            work = folder / 'stages' / spec['id']
            work.mkdir(parents=True)
            xml, log = work / 'junit.xml', work / 'run.log'
            stage['log'] = str(log.relative_to(folder))
            start = time.monotonic()
            try:
                if spec.get('runner') == 'ctest':
                    rc, stage['cases'] = ctest.run(spec, xml, log, run_logged)
                else:
                    cmd = ([str(binary)] if target == 'host' else [str(ROOT/'scripts/run_qemu.sh'), f'--binary={binary}'])
                    opts = [f"--match={spec['match']}", f"--repeat={spec['repeat']}", f"--seed={spec['seed']}",
                            f"--timeout-ms={spec['timeout_ms']}", f'--junit={xml}']
                    opts += ['--'+k+'='+spec[k] for k in ('type','source') if k in spec]
                    rc = run_logged(cmd + opts, log, spec['budget_s'], dict(os.environ, RUNT_SERIAL_LOG=str(work/'serial.log')))
                    if rc not in (0, 1): raise ValueError(f'runner exited {rc}; see run.log')
                    stage['cases'] = read_cases(xml, spec, rc)
                stage['exit_code'] = rc
                if not rc and not any(c['status'] == 'pass' for c in stage['cases']):
                    raise ValueError('all selected tests skipped; stage did not verify anything')
                stage['status'] = 'failed' if rc else 'passed'
            except (ValueError, OSError, subprocess.TimeoutExpired) as e:
                stage.update(status='error', reason=(f'stage exceeded {spec["budget_s"]} s budget' if
                             isinstance(e, subprocess.TimeoutExpired) else str(e)))
            stage['elapsed_s'] = round(time.monotonic() - start, 3)
        done[spec['id']] = stage['status']
        notify('running', stage)
        print(f"{spec['id']}: {stage['status']} ({len(stage['cases'])} test executions) {stage['reason']}", flush=True)

    rc = 2 if 'error' in done.values() else int('failed' in done.values())
    summary['exit_code'] = rc
    summary['status'] = ('passed', 'failed', 'error')[rc]
    save_reports(folder, summary)
    print(f"{summary['status'].upper()}: {folder / 'index.html'}")
    return rc


def main():
    parser = argparse.ArgumentParser(prog='runt')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('workflow', help='run a named, multi-stage test workflow')
    p.add_argument('plan', type=Path)
    p.add_argument('--target', choices=['host', 'qemu'], default='host')
    p.add_argument('--binary', type=Path, help='your test executable, compiled for the selected target')
    p.add_argument('--out', type=Path, default=Path('runt-reports'), help='parent for a new run directory')
    p.add_argument('--dry-run', action='store_true', help='validate and print the expanded plan')
    p.add_argument('--ctest-build', type=Path, help='configured CMake build tree for host CTest stages')
    p.add_argument('--ctest-config', help='CTest multi-configuration build configuration, e.g. Debug')
    p = sub.add_parser('dashboard', help='serve the local workflow editor and live test dashboard')
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--workflows', type=Path, default=ROOT/'workflows')
    p.add_argument('--out', type=Path, default=ROOT/'runt-reports'/'dashboard')
    p.add_argument('--host-binary', type=Path, help='use this runt-linked host executable')
    p.add_argument('--qnx-binary', type=Path, help='use this runt-linked x86_64 QNX executable')
    p.add_argument('--ctest-build', type=Path, help='enable host CTest discovery in this configured build tree')
    p.add_argument('--ctest-config', help='CTest multi-configuration build configuration')
    p = sub.add_parser('compare',help='compare two completed run directories or summary.json files')
    p.add_argument('baseline',type=Path)
    p.add_argument('candidate',type=Path)
    p.add_argument('--json',action='store_true')
    args = parser.parse_args()
    try:
        if args.command == 'compare':
            from .run_compare import cli
            return cli(args)
        if args.command == 'dashboard':
            from .dashboard import serve
            return serve(args)
        return workflow(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f'runt: {e}', file=sys.stderr)
        return 2
