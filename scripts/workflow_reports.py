"""Read per-stage evidence once and use the same outcomes for every report."""
from collections import defaultdict
from html import escape
import json
import math
import re
import xml.etree.ElementTree as ET


def read_cases(path, spec, rc):
    try:
        root = ET.parse(path).getroot()
        if root.tag != 'testsuite':
            raise ValueError('expected testsuite')
        cases, coverage = [], defaultdict(set)
        for node in root.findall('testcase'):
            attrs = node.attrib
            name, kind, source = attrs['runt-name'], attrs['runt-type'], attrs['classname']
            iteration, seed = int(attrs['runt-iteration']), int(attrs['runt-seed'])
            if (not 1 <= iteration <= spec['repeat'] or kind != spec.get('type', kind)
                    or source != spec.get('source', source) or seed != (spec['seed'] + iteration - 1) % 2**32):
                raise ValueError('unexpected type, iteration, or seed')
            identity = (name, kind, source)
            if identity in coverage[iteration]:
                raise ValueError('duplicate testcase in iteration')
            coverage[iteration].add(identity)
            children = list(node)
            if len(children) > 1 or (children and children[0].tag not in ('failure', 'error', 'skipped')):
                raise ValueError('unexpected testcase outcome')
            status = children[0].tag if children else 'pass'
            if not re.fullmatch(r'\d+\.\d{3}', attrs['time']):
                raise ValueError('expected duration in seconds to millisecond precision')
            cases.append(dict(name=name, type=kind, source=source, iteration=iteration, seed=seed,
                              status=status, outcome=children[0].get('type', status) if children else 'pass',
                              message=children[0].get('message', '') if children else '',
                              duration_ms=int(attrs['time'].replace('.', ''))))
        expected = [len(cases)] + [sum(c['status'] == k for c in cases) for k in ('failure', 'error', 'skipped')]
        if (not cases or len(coverage) != spec['repeat'] or any(ids != coverage[1] for ids in coverage.values())
                or expected != [int(root.attrib[k]) for k in ('tests', 'failures', 'errors', 'skipped')]
                or bool(rc) != bool(expected[1] + expected[2])):
            raise ValueError('incomplete results or disagreement between counts and exit status')
        return cases
    except (ValueError, ET.ParseError, KeyError) as e:
        raise ValueError(f'invalid stage JUnit: {e}') from e


def rollup(cases):
    times = sorted(c['duration_ms'] for c in cases)
    return dict(executions=len(cases), **{s: sum(c['status'] == s for c in cases)
                for s in ('pass', 'skipped', 'failure', 'error')},
                p50_ms=times[(len(times)-1)//2] if times else None,
                p95_ms=times[math.ceil(len(times)*.95)-1] if times else None,
                max_ms=max(times, default=None))


def xml_text(value):
    return re.sub('[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '\ufffd', str(value))


def junit(folder, summary):
    root = ET.Element('testsuites', name=xml_text(summary['workflow']))
    totals = dict(tests=0, skipped=0, failures=0, errors=0)
    duration = 0
    for stage in summary['stages']:
        suite = ET.SubElement(root, 'testsuite', name=stage['id'])
        props = ET.SubElement(suite, 'properties')
        for k in ('status', 'reason'):
            ET.SubElement(props, 'property', name='stage.' + k, value=xml_text(stage[k]))
        counts = dict.fromkeys(totals, 0)
        ms = 0
        for c in stage['cases']:
            tc = ET.SubElement(suite, 'testcase', classname=stage['id'] + '.' + c['source'],
                    name=f"{c['name']} [{c['iteration']}]", time=f"{c['duration_ms']/1000:.3f}",
                    attrib={'runt-type': c['type'], 'runt-iteration': str(c['iteration'])})
            if c['seed'] is not None: tc.set('runt-seed', str(c['seed']))
            if c.get('runner'): tc.set('runner', c['runner'])
            counts['tests'] += 1
            ms += c['duration_ms']
            if c['status'] != 'pass':
                counts[{'skipped':'skipped','error':'errors','failure':'failures'}[c['status']]] += 1
                ET.SubElement(tc, c['status'], type=c['outcome'], message=c['message'])
        if stage['status'] == 'error':
            tc = ET.SubElement(suite, 'testcase', classname='workflow', name=stage['id'] + ' (runner)')
            ET.SubElement(tc, 'error', type='workflow', message=xml_text(stage['reason'] or 'no stage passed or failed'))
            counts['tests'] += 1
            counts['errors'] += 1
        suite.attrib.update({k: str(v) for k, v in counts.items()}, time=f'{ms/1000:.3f}')
        duration += ms
        for k in counts:
            totals[k] += counts[k]
    root.attrib.update({k: str(v) for k, v in totals.items()}, time=f'{duration/1000:.3f}')
    ET.ElementTree(root).write(folder/'junit.xml', encoding='utf-8', xml_declaration=True)


def html_report(summary):
    def h(value): return '—' if value is None else escape(str(value))

    def table(columns, rows):
        return ('<table><thead><tr>' + ''.join(f'<th>{h(c)}</th>' for c in columns) + '</tr></thead><tbody>' +
                ''.join('<tr>' + ''.join(f'<td>{h(v)}</td>' for v in row) + '</tr>' for row in rows) + '</tbody></table>')

    out = ['<!doctype html><html lang="en"><meta charset="utf-8"><title>runt workflow report</title>',
           '<style>body{font:16px system-ui;max-width:1100px;margin:2em auto;padding:0 1em;color:#192330}table{border-collapse:collapse;width:100%;margin:1em 0}th,td{text-align:left;border-bottom:1px solid #ccd3da;padding:.4em}td{overflow-wrap:anywhere}th{background:#edf2f5}details{margin:1em 0}a{color:#00528a}</style>',
           f"<h1>{h(summary['workflow'])}</h1><p><b>{h(summary['status'].upper())}</b> · {h(summary['target'])} · "
           '<a href="summary.json">JSON</a> · <a href="junit.xml">JUnit XML</a></p>',
           '<h2>Stages</h2>', table(['Stage','Status','Executions','Wall time (s)','Reason'],
                ((s['id'],s['status'],len(s['cases']),s['elapsed_s'],s['reason']) for s in summary['stages'])),
           '<h2>By test type</h2>', table(['Type','Passed','Skipped','Failed assertions','Errors','p50 ms','p95 ms','Max ms'],
                ((k, *(v[x] for x in ('pass','skipped','failure','error','p50_ms','p95_ms','max_ms'))) for k,v in summary['by_type'].items()))]
    if summary['mixed_results']:
        out += ['<h2>Tests with both passing and failing iterations</h2>', table(['Stage','Test','Failing seeds'],
                ((m['stage'],m['test'],', '.join(map(str,m['failing_seeds']))) for m in summary['mixed_results']))]
    out.append('<h2>Test executions</h2>')
    for s in summary['stages']:
        out.append(f"<details{' open' if s['status'] in ('failed','error') else ''}><summary>{h(s['id'])} — {h(s['status'])}</summary>")
        if 'log' in s: out.append(f'<p><a href="{h(s["log"])}">Stage log</a></p>')
        if s['cases']:
            out.append(table(['Test','Type','Iteration','Seed','Outcome','ms','Diagnostic'],
                        ((c['name'],c['type'],c['iteration'],c['seed'],c['outcome'],c['duration_ms'],c['message']) for c in s['cases'])))
        out.append('</details>')
    return '\n'.join(out) + '</html>\n'


def save_reports(folder, summary):
    grouped = defaultdict(list)
    mixed = []
    for s in summary['stages']:
        series = defaultdict(list)
        for c in s['cases']:
            grouped[c['type']].append(c)
            series[(c['source'], c['name'])].append(c)
        for (source, name), attempts in series.items():
            bad = [c['seed'] for c in attempts if c['status'] in ('failure', 'error')]
            if bad and any(c['status'] == 'pass' for c in attempts):
                mixed.append(dict(stage=s['id'], source=source, test=name, failing_seeds=bad))
    summary['by_type'] = {k:rollup(cs) for k,cs in sorted(grouped.items())}
    summary['totals'] = rollup([c for cs in grouped.values() for c in cs])
    summary['mixed_results'] = mixed
    (folder/'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    junit(folder, summary)
    (folder/'index.html').write_text(html_report(summary), encoding='utf-8')
