"""Optional end-to-end check: requires Python Playwright and its headless Chromium.

Run from the repository after `make check`. Pass --qnx-url http://127.0.0.1:PORT
to also discover and execute a real guest test on a forwarded dashboard.
"""
import argparse
import json
import shutil
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright, expect

from check_dashboard import ROOT, service
from check_adapters import configure, planfile


def host(page, work, url):
    page.goto(url + '/#editor')
    page.get_by_label('Workflow name', exact=True).fill('Browser seed probe')
    page.get_by_label('Filename').fill('browser-probe')
    card = page.locator('.stage-card').first
    card.get_by_label('Test type').fill('stress')
    card.get_by_label('Stage ID').fill('load')
    card.get_by_label('Base seed').fill('0')
    card.get_by_label('Iterations').fill('3')
    page.get_by_role('button',name='+ Add stage').click()
    second = page.locator('.stage-card').nth(1)
    second.get_by_label('Test type').fill('stress'); second.get_by_label('Base seed').fill('42')
    second.get_by_role('button',name='Move up').click()
    expect(card.get_by_label('Base seed')).to_have_value('42')
    card.get_by_role('button',name='Move down').click()
    second.get_by_label('Dependency rule').select_option('custom')
    second.get_by_role('checkbox',name='load').check()
    second.get_by_label('Run condition').select_option('failure')
    page.get_by_role('button',name='Save workflow').click()
    expect(page.get_by_role('status')).to_contain_text('Saved browser-probe.json')
    plan = work/'plans/browser-probe.json'
    resolved = json.loads(subprocess.check_output([str(ROOT/'runt'),'workflow',str(plan),'--dry-run']))
    assert resolved['stages'][1]['needs']==['load'] and resolved['stages'][1]['when']=='failure'
    page.get_by_role('link',name='Run tests').click()
    page.get_by_role('button',name='Run',exact=True).click()
    expect(page.get_by_text('3 passed · 1 failed · 0 errors · 0 skipped')).to_be_visible()
    failure = page.locator('.case').filter(has=page.get_by_role('button',name='Rerun with this seed'))
    expect(failure).to_contain_text('iteration 2 · seed 1'); expect(failure).to_contain_text('assertion:')
    failure.get_by_role('button',name='Save to workflow').click()
    failure.get_by_role('button',name='Save regression').click()
    expect(failure).to_contain_text('Saved: regressions.json / regression-1')
    regression=json.loads((work/'plans/regressions.json').read_text())['stages'][0]
    assert regression['seed']==1 and regression['needs']==[] and regression['match']=='replayable_input'
    failure.get_by_role('button',name='Rerun with this seed').click()
    expect(page.get_by_role('heading',name='Replay replayable_input · seed 1')).to_be_visible()
    expect(page.get_by_text('0 passed · 1 failed · 0 errors · 0 skipped')).to_be_visible()
    expect(page.locator('.case')).to_contain_text('iteration 1 · seed 1')
    print('Host browser: saved/reordered a plan, exercised its failure branch, replayed only the seed-1 failure.')
    page.get_by_role('link',name='Run tests').click()
    page.get_by_label('Run mode').select_option('tests'); page.get_by_role('button',name='Discover tests').click()
    page.get_by_role('checkbox',name='stress / replayable_input').check()
    page.get_by_label('Stress iterations').fill('2'); page.get_by_role('button',name='Run',exact=True).click()
    expect(page.get_by_text('1 passed · 1 failed · 0 errors · 0 skipped')).to_be_visible()
    print('Host browser: discovered and ran an individual stress test with two iterations.')


def qnx(page, base):
    page.goto(base); page.get_by_role('combobox',name='Target',exact=True).select_option('qemu')
    page.get_by_label('Run mode').select_option('tests'); page.get_by_role('button',name='Discover tests').click()
    check = page.get_by_role('checkbox',name='smoke / buffer_ready'); check.wait_for(timeout=300_000); check.check()
    page.get_by_role('button',name='Run',exact=True).click()
    expect(page.locator('#result .badge.running').first).to_be_visible(timeout=60_000)
    expect(page.get_by_text('1 passed · 0 failed · 0 errors · 0 skipped')).to_be_visible(timeout=300_000)
    serial = page.get_by_role('link',name='Guest serial').get_attribute('href')
    evidence = page.request.get(base.rstrip('/')+serial).text()
    assert 'QNX noname 8.0.0' in evidence and 'buffer_ready' in evidence and '== runt exit: 0 ==' in evidence
    print('QNX browser: live running stage, then one passed; guest serial confirms QNX 8.0.0 x86_64.', serial)


def external(page,w):
    build=w/'cmake'; configure(build); (w/'plans').mkdir(); planfile(w/'plans/gates.json')
    options=['--ctest-build',str(build)]
    with service(w,*options) as url:
        page.goto(url); page.get_by_role('button',name='Run',exact=True).click()
        expect(page.get_by_text('3 passed · 0 failed · 0 errors · 1 skipped')).to_be_visible()
        baseline=page.url.split('/')[-1]
        configure(build,True); page.get_by_role('link',name='Run tests').click()
        page.get_by_role('button',name='Run',exact=True).click()
        expect(page.get_by_text('1 passed · 1 failed · 0 errors · 1 skipped')).to_be_visible()
        candidate=page.url.split('/')[-1]
    # The comparison and exact foreign rerun must also work across restarts.
    with service(w,*options) as url:
        page.goto(f'{url}/#results/{candidate}'); page.get_by_text('Compare with another run').click()
        page.get_by_label('Baseline run').select_option(baseline); page.get_by_role('button',name='Compare runs').click()
        expect(page.get_by_text('regression',exact=True)).to_be_visible()
        expect(page.get_by_text('next: passed → skipped',exact=False)).to_contain_text('contract=failed')
        failure=page.locator('.case').filter(has=page.get_by_role('button',name='Rerun test',exact=True))
        expect(failure).to_contain_text('contract.a[1]+'); expect(failure).not_to_contain_text('seed')
        failure.get_by_role('button',name='Save to workflow').click()
        failure.get_by_label('Destination workflow').select_option('gates')
        failure.get_by_role('button',name='Save regression').click()
        expect(failure).to_contain_text('Saved: gates.json / regression-1')
        failure.get_by_role('button',name='Save regression').click(); expect(failure).to_contain_text('Already saved')
        saved=json.loads((w/'plans/gates.json').read_text())['stages']
        assert len(saved)==3 and saved[-1]['test']=='contract.a[1]+' and 'seed' not in saved[-1]
        failure.get_by_role('button',name='Rerun test',exact=True).click()
        expect(page.get_by_text('0 passed · 1 failed · 0 errors · 0 skipped')).to_be_visible()
        page.get_by_role('link',name='Run tests').click(); page.get_by_label('Run mode').select_option('tests')
        page.get_by_label('Test runner').select_option('ctest'); page.get_by_role('button',name='Discover tests').click()
        page.get_by_role('checkbox',name='ctest / contractXa1').check(); page.get_by_role('button',name='Run',exact=True).click()
        expect(page.get_by_text('1 passed · 0 failed · 0 errors · 0 skipped')).to_be_visible()
    print('CTest browser: discovered tests, compared archived runs, saved a regression and reran only the named failure.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--qnx-url'); args = p.parse_args()
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(); page = browser.new_page(); problems = []
        page.on('pageerror',lambda e: problems.append(str(e)))
        with service(Path(tmp),'--host-binary',str(ROOT/'runt_check_cases')) as url: host(page,Path(tmp),url)
        if shutil.which('ctest') and shutil.which('cmake'):
            w=Path(tmp)/'external'; w.mkdir(); external(page,w)
        if args.qnx_url: qnx(page,args.qnx_url)
        assert not problems, problems
        browser.close()
