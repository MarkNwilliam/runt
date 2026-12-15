"""Run the tests registered in one trusted, already configured CMake build tree."""
import json
import math
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET


class CTest:
    def __init__(self, build, config=None):
        self.build = build.resolve()
        exe = shutil.which('ctest')
        if not exe or not (self.build/'CTestTestfile.cmake').is_file():
            raise ValueError('--ctest-build needs a configured CTest build directory and ctest on PATH')
        self.cmd = [exe, '--test-dir', str(self.build)] + (['-C', config] if config else [])

    def discover(self):
        p = subprocess.run(self.cmd + ['--show-only=json-v1'], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30)
        if p.returncode:
            raise ValueError('CTest discovery failed: ' + p.stderr[-1500:])
        info = json.loads(p.stdout)
        if info.get('kind') != 'ctestInfo': raise ValueError('expected CTest JSON discovery output')
        names = [test['name'] for test in info['tests']]
        if not names: raise ValueError('no CTest registrations in this build/configuration')
        if len(names) != len(set(names)): raise ValueError('CTest registrations must have unique names for individual selection')
        return [dict(name=n, runner='ctest', type='ctest', source='CTest') for n in names]

    def run(self, spec, xml, log, run_logged):
        cmd = self.cmd + ['--output-on-failure', '--no-tests=error', '--output-junit', str(xml)]
        if 'test' in spec:
            # CMake's regex dialect is not Python's. Escape its metacharacters only.
            literal = re.sub(r'([\\.^$|()\[\]*+?])', r'\\\1', spec['test'])
            cmd += ['-R', '^' + literal + '$']
        rc = run_logged(cmd, log, spec['budget_s'], os.environ)
        if rc not in (0, 8) or not xml.is_file():
            raise ValueError(f'CTest exited {rc} without usable results; see run.log (requires CTest 3.21+)')
        try:
            root = ET.parse(xml).getroot()
            cases = []
            for tc in root.findall('testcase'):
                name = tc.attrib['name']; state = tc.get('status', 'run')
                issue = next((n for n in tc if n.tag in ('failure','error','skipped')), None)
                status = issue.tag if issue is not None else {'run':'pass','disabled':'skipped','notrun':'error'}.get(state, 'error')
                outcome = (issue.get('message') or issue.get('type') or status) if issue is not None else state
                message = (tc.findtext('system-out') or (issue.text if issue is not None else '') or '').strip()[-2000:] if status!='pass' else ''
                seconds = float(tc.get('time','0'))
                if not math.isfinite(seconds) or seconds < 0: raise ValueError('invalid duration')
                cases.append(dict(name=name, type='ctest', runner='ctest', source='CTest', seed=None, iteration=1,
                                  status=status, outcome=outcome, message=message, duration_ms=round(1000*seconds)))
            names = [c['name'] for c in cases]
            if (root.tag != 'testsuite' or not cases or len(names) != len(set(names)) or
                    len(names) != int(root.attrib['tests']) or ('test' in spec and spec['test'] not in names)):
                raise ValueError('incomplete or empty CTest selection')
            failed = any(c['status'] in ('error','failure') for c in cases)
            if failed != bool(rc): raise ValueError(f'case results disagree with exit {rc}')
            return int(failed), cases
        except (ValueError, KeyError, ET.ParseError) as e:
            raise ValueError(f'invalid CTest JUnit: {e}; see run.log') from e
