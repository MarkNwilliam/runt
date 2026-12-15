"""Compare evidence by identity, not result ordering or elapsed time."""
import json


def read_summary(path):
    if path.is_dir(): path = path/'summary.json'
    return json.loads(path.read_text(encoding='utf-8'))


def compare(before, after):
    def index(report):
        stages, cases = {}, {}
        for s in report['stages']:
            sid = s['id']; stages[sid] = (s['status'], s.get('reason',''))
            for c in s['cases']:
                key = (sid, s.get('runner','runt'), c['type'], c['source'], c['name'], c['seed'])
                cases[key] = (c['status'], c['outcome'], c['message'])
        return stages,cases

    try:
        for r in (before,after):
            if r['version'] != 1 or r['status'] not in ('passed','failed','error'):
                raise ValueError('expected completed workflow reports')
        ls,lc = index(before); rs,rc = index(after)
        stage_changes, case_changes = [], []
        for sid in dict.fromkeys([*ls,*rs]):
            left = ls.get(sid,('absent','')); right = rs.get(sid,('absent',''))
            if left != right:
                stage_changes.append(dict(stage=sid,before=left[0],after=right[0],before_reason=left[1],after_reason=right[1]))
        for key in dict.fromkeys([*lc,*rc]):
            left, right = lc.get(key), rc.get(key)
            if left == right: continue
            bad = ('error','failure')
            change = ('added' if left is None else 'not executed' if right is None else
                      'regression' if left[0]=='pass' and right[0] in bad else
                      'fixed' if left[0] in bad and right[0]=='pass' else 'changed')
            fields = ('stage','runner','type','source','name','seed')
            case_changes.append(dict(zip(fields,key), change=change, before=left[1] if left else 'absent',
                                     after=right[1] if right else 'absent', before_status=left[0] if left else 'absent',
                                     after_status=right[0] if right else 'absent', diagnostic=(right or left)[2]))
        return dict(baseline=f"{before['workflow']} ({before['target']}, {before['status']})",
                    candidate=f"{after['workflow']} ({after['target']}, {after['status']})",
                    stages=stage_changes, cases=case_changes)
    except (KeyError,TypeError,AttributeError) as e:
        raise ValueError('expected two completed runt summary.json reports') from e


def cli(args):
    result = compare(read_summary(args.baseline),read_summary(args.candidate))
    if args.json:
        print(json.dumps(result,indent=2)); return 0
    print(result['baseline'], '→', result['candidate'])
    for s in result['stages']:
        print(f"stage {s['stage']}: {s['before']} → {s['after']} {s['after_reason']}")
    for c in result['cases']:
        seed = f" seed {c['seed']}" if c['seed'] is not None else ''
        print(f"{c['change']}: {c['stage']}/{c['name']}{seed}: {c['before']} → {c['after']} {c['diagnostic']}")
    print(f"{len(result['stages'])} stage changes; {len(result['cases'])} case changes")
    return 0
