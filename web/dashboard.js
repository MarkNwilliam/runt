'use strict';
// No templates interpolate workflow names, logs, or diagnostics as markup.
const $ = id => document.getElementById(id);
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined && text !== null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function option(value, text = value) { const n = el('option', text); n.value = value; return n; }
function label(text, input) { const n = el('label', text); n.append(input); return n; }
function btn(text, fn, disabled = false) {
  const n = el('button', text); n.disabled = disabled; n.onclick = () => guard(fn); return n;
}
function notice(text = '', bad = false) {
  $('notice').textContent = text; $('notice').hidden = !text; $('notice').classList.toggle('bad', bad);
}
async function guard(fn) { try { await fn(); } catch (e) { notice(e.message, true); } }
async function api(path, data) {
  const options = data === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json', 'X-Runt-Dashboard':'1'}, body:JSON.stringify(data)};
  const r = await fetch('/api/' + path, options); const body = await r.json();
  if (!r.ok) throw Error(body.error || `HTTP ${r.status}`);
  return body;
}
let config, currentPage, draft, opened, revision, dirty = false;
let inventory = [], discovering = false, runID = '', timer, viewGeneration = 0, previewGeneration = 0;
const badge = status => el('span', status, 'badge ' + status);

function fillSelect(id, values, wanted) {
  const s = $(id); const previous = wanted || s.value;
  s.replaceChildren(...values.map(v => option(v, v + '.json')));
  if (values.includes(previous)) s.value = previous;
}
async function refresh(wanted) {
  config = await api('config');
  fillSelect('workflow', config.workflows, wanted);
  fillSelect('edit-picker', config.workflows, wanted);
  $('target').options[1].disabled = !config.qemu;
  $('history').replaceChildren(...config.runs.map(r => option(r.id, `${r.name} · ${r.status} · ${r.id}`)));
  if (config.runs.some(r => r.id === runID)) $('history').value = runID;
}
async function navigate() {
  clearTimeout(timer); ++viewGeneration;
  const [part, requested] = location.hash.slice(1).split('/');
  currentPage = ['editor','results'].includes(part) ? part : 'run';
  for (const name of ['run','editor','results']) $(name).hidden = name !== currentPage;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#' + currentPage) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');
  }
  notice();
  if (currentPage === 'run') await preview();
  if (currentPage === 'editor' && !draft) await loadEditor();
  if (currentPage === 'results') {
    runID = requested || runID; await refresh();
    if (currentPage !== 'results') return;
    runID = requested || $('history').value;
    if (runID) await watch(); else $('result').replaceChildren(el('p','No runs in this session. Start one from Run tests.'));
  }
}

function selected() { return [...$('tests').querySelectorAll('input:checked')].map(n => inventory[Number(n.value)]); }
async function preview() {
  const token = ++previewGeneration, byPlan = $('mode').value === 'workflow', qnx = $('target').value === 'qemu';
  $('target-hint').textContent = qnx ? 'Runs inside a fresh QNX guest for each executed stage.' :
    'Runs on this workstation.' + (!config.qemu ? ' QNX is available when the dashboard runs on a configured Linux build host.' : '');
  $('workflow-picker').hidden = !byPlan; $('test-picker').hidden = byPlan;
  $('runner').options[1].disabled = qnx || !config.ctest;
  if (qnx) $('runner').value='runt';
  $('launch').disabled = byPlan ? !$('workflow').value : !selected().length || discovering;
  const box = $('preview'); box.replaceChildren();
  if (byPlan && $('workflow').value) {
    const {plan} = await api('workflows/' + $('workflow').value);
    if (token !== previewGeneration) return;
    box.append(el('h3', plan.name));
    plan.stages.forEach((s,i) => {
      const line = el('div',null,'stage-line'); line.append(el('code', `${i+1}. ${s.id}`), badge(s.when || 'success')); box.append(line);
    });
  } else if (!byPlan) {
    const cases = selected(); box.append(el('h3',`${cases.length} selected`));
    cases.forEach(c => box.append(el('div',`${c.type} / ${c.name}`,'case')));
  } else box.append(el('p','Create your first plan in the workflow editor.'));
}
async function discover() {
  discovering = true; $('discover').disabled = $('runner').disabled = $('target').disabled = true;
  $('discovery-hint').textContent = $('target').value === 'qemu' ? 'Booting QNX to read test registrations…' : 'Reading test registrations…';
  inventory = []; $('tests').replaceChildren(); await preview();
  try {
    inventory = await api('discover', {target:$('target').value,runner:$('runner').value});
    inventory.forEach((c,i) => {
      const n = el('input'); n.type = 'checkbox'; n.value = i; n.onchange = () => guard(preview);
      const l = el('label',null,'check'); l.append(n,`${c.type} / ${c.name}`); l.title = c.source; $('tests').append(l);
    });
    $('discovery-hint').textContent = `${inventory.length} tests discovered on this target.`;
  } catch (e) { $('discovery-hint').textContent = 'Discovery did not complete.'; throw e; }
  finally { discovering = false; $('discover').disabled = $('runner').disabled = $('target').disabled = false; await preview(); }
}
async function launch() {
  const override = $('stress-repeat'); if (!override.reportValidity()) return;
  const data = {target:$('target').value};
  if ($('mode').value === 'workflow') data.workflow = $('workflow').value; else data.tests = selected();
  if (override.value !== '') data.stress_repeat = Number(override.value);
  $('launch').disabled = true;
  try { const r = await api('runs', data); location.hash = 'results/' + r.id; }
  finally { await preview(); }
}

function initDraft(plan, slug, rev) {
  draft = plan; opened = slug; revision = rev; dirty = false;
  $('plan-name').value = plan.name; $('slug').value = slug || 'my-workflow'; renderEditor();
}
async function loadEditor() {
  if (dirty && !confirm('Discard unsaved editor changes?')) return;
  const slug = $('edit-picker').value;
  if (slug) { const d = await api('workflows/' + slug); initDraft(d.plan, slug, d.revision); }
  else newDraft(false);
}
function newDraft(ask = true) {
  if (ask && dirty && !confirm('Discard unsaved editor changes?')) return;
  initDraft({version:1, name:'My test workflow', stages:[{id:'smoke', type:'smoke'}]}, '', null);
}
function move(i, step) {
  const s = draft.stages.splice(i,1)[0]; draft.stages.splice(i+step,0,s); dirty = true; renderEditor();
}
function field(s, key, title, placeholder, numeric = false) {
  const n = el('input'); n.value = s[key] ?? ''; n.placeholder = placeholder;
  if (numeric) { n.type = 'number'; n.step = '1'; }
  n.oninput = () => {
    dirty = true;
    if (!n.value && key !== 'id') delete s[key]; else s[key] = numeric ? Number(n.value) : n.value;
  };
  if (key === 'id') {
    let old = s.id;
    n.onchange = () => {
      if (s.id && !draft.stages.some(t => t !== s && t.id === s.id)) {
        for (const t of draft.stages) if (t.needs) t.needs = t.needs.map(d => d === old ? s.id : d);
      }
      old = s.id;
      // Update just the dependency choices. Replacing inputs during blur can
      // discard the very next edit or click when a user tabs to another field.
      document.querySelectorAll('#stage-editor fieldset').forEach((node,i) => {
        node.replaceWith(dependencies(draft.stages[i],i));
      });
    };
  }
  return label(title,n);
}
function dependencies(s,i) {
    const deps = el('fieldset'); deps.append(el('legend','Dependencies'));
    const mode = el('select'); mode.append(option('previous','Previous stage (automatic)'),option('custom','Choose dependencies (none = independent)'));
    mode.value = 'needs' in s ? 'custom':'previous'; deps.append(label('Dependency rule',mode));
    mode.onchange = () => { if (mode.value === 'previous') delete s.needs; else s.needs=[]; dirty=true; renderEditor(); };
    if (mode.value === 'custom') {
      const earlier = draft.stages.slice(0,i).map(t=>t.id);
      for (const dep of new Set([...earlier, ...s.needs])) {
        const check=el('input'); check.type='checkbox'; check.checked=s.needs.includes(dep);
        check.onchange=()=>{s.needs=check.checked?[...s.needs,dep]:s.needs.filter(d=>d!==dep); dirty=true; renderEditor();};
        const l=el('label',null,'check'); l.append(check, dep + (earlier.includes(dep)?'':' — not earlier; reorder or uncheck')); deps.append(l);
      }
      if (!earlier.length && !s.needs.length) deps.append(el('small','Independent stage.'));
    }
    return deps;
}
function renderEditor() {
  const box = $('stage-editor'); box.replaceChildren();
  draft.stages.forEach((s,i) => {
    const card = el('article',null,'stage-card'), row = el('div',null,'row');
    row.append(el('strong', `Stage ${i+1}`), btn('Move up',()=>move(i,-1), i===0), btn('Move down',()=>move(i,1), i===draft.stages.length-1),
      btn('Remove',()=>{draft.stages.splice(i,1); dirty=true; renderEditor();},draft.stages.length===1));
    card.append(row); const fields = el('div',null,'fields');
    const runner=el('select'); runner.append(option('runt','runt'),option('ctest','CTest (host)'));
    runner.value=s.runner||'runt'; runner.onchange=()=>{
      for(const k of ['test','match','type','source','timeout_ms','seed','repeat']) delete s[k];
      s.runner=runner.value; dirty=true; renderEditor();
    };
    fields.append(field(s,'id','Stage ID','Required'),label('Stage runner',runner));
    if(s.runner==='ctest') fields.append(field(s,'test','Exact CTest name','All registered tests'));
    else { fields.append(field(s,'type','Test type','All types'),field(s,'match','Name glob','*'));
      if ('source' in s) fields.append(field(s,'source','Source file','All sources')); }
    const when = el('select'); when.append(option('success','On success'), option('failure','After a failure'), option('always','Always'));
    when.value = s.when || 'success'; when.onchange = () => {s.when=when.value; dirty=true;}; fields.append(label('Run condition',when)); card.append(fields);
    card.append(dependencies(s,i)); const nums=el('div',null,'fields');
    if(s.runner!=='ctest') nums.append(field(s,'repeat','Iterations','1',true),field(s,'seed','Base seed','1',true),field(s,'timeout_ms','Test timeout (ms)','5000',true));
    nums.append(field(s,'budget_s','Stage budget (s)','300',true));
    card.append(nums); box.append(card);
  });
}
async function save() {
  const slug = $('slug').value.trim(); draft.name = $('plan-name').value;
  const d = await api('workflows',{slug, plan:draft, revision:slug === opened ? revision : null});
  initDraft(d.plan,slug,d.revision); await refresh(slug); notice(`Saved ${slug}.json. It is ready on the Run tests screen.`);
}

function artifact(id,path,text) { const a=el('a',text); a.href=`/artifacts/${id}/${path}`; a.target='_blank'; a.rel='noopener'; return a; }
function regressionForm(id,stage,i) {
  const form=el('div'), picker=el('select'), slug=el('input'), result=el('p',null,'hint');
  picker.append(option('','New workflow…'),...config.workflows.map(s=>option(s,s+'.json')));
  if(config.workflows.includes('regressions')) picker.value='regressions';
  slug.value='regressions'; const name=label('New filename',slug); name.hidden=!!picker.value;
  picker.onchange=()=>{name.hidden=!!picker.value;};
  const save=btn('Save regression',async()=>{
    const r=await api(`runs/${id}/regression`,{stage,case:i,workflow:picker.value||slug.value.trim()});
    result.textContent=`${r.added?'Saved':'Already saved'}: ${r.workflow}.json / ${r.stage}`;
    await refresh(r.workflow);
  });
  form.append(label('Destination workflow',picker),name,save,result); return form;
}
function showCases(container,s,id,complete,canReplay) {
  const failures=s.cases.filter(c=>['failure','error'].includes(c.status));
  const rows=s.cases.map((c,i)=>({c,i})).sort((a,b)=>Number(['failure','error'].includes(b.c.status))-Number(['failure','error'].includes(a.c.status)));
  const details=el('details'); details.open=failures.length>0; details.append(el('summary',`${rows.length} executions · ${failures.length} failed`));
  let cursor=0;
  function more() {
    for (const {c,i} of rows.slice(cursor,cursor+40)) {
      const d=el('div',null,'case'); d.append(badge(c.status), ' ', el('code',c.name), el('div',`${c.type}${c.seed == null ? '' : ` · iteration ${c.iteration} · seed ${c.seed}`} · ${c.duration_ms} ms`,'muted'));
      if (c.message) d.append(el('div',`${c.outcome}: ${c.message}`,'diagnostic'));
      if (complete && ['failure','error'].includes(c.status)) {
        let form;
        d.append(btn(c.seed==null?'Rerun test':'Rerun with this seed', async()=>{
          const r=await api(`runs/${id}/replay`,{stage:s.id,case:i}); location.hash='results/'+r.id;
        },!canReplay), ' ', btn('Save to workflow',()=>{
          if(form) form.hidden=!form.hidden;
          else {form=regressionForm(id,s.id,i); d.append(form);}
        }));
      }
      details.append(d);
    }
    cursor+=40;
    if (cursor<rows.length) {const b=btn('Show more executions',()=>{b.remove();more();}); details.append(b);}
  }
  more(); container.append(details);
}
function comparison(r) {
  const panel=el('details'), baseline=el('select'), output=el('div');
  panel.append(el('summary','Compare with another run'));
  const candidates=config.runs.filter(x=>x.id!==r.id && ['passed','failed','error'].includes(x.status));
  if(!candidates.length){panel.append(el('p','Complete a second run to compare outcomes.')); return panel;}
  candidates.forEach(x=>baseline.append(option(x.id,`${x.name} · ${x.status} · ${x.id}`)));
  panel.append(label('Baseline run',baseline),btn('Compare runs',async()=>{
    const diff=await api(`compare/${baseline.value}/${r.id}`); output.replaceChildren(el('h3',`${diff.baseline} → ${diff.candidate}`));
    output.append(el('p',`${diff.stages.length} stage changes · ${diff.cases.length} case changes`));
    diff.stages.forEach(s=>output.append(el('div',`${s.stage}: ${s.before} → ${s.after}${s.after_reason?' · '+s.after_reason:''}`,'case')));
    let n=0; function more(){
      for(const c of diff.cases.slice(n,n+40)) {
        const row=el('div',null,'case'), seed=c.seed==null?'':` · seed ${c.seed}`;
        row.append(el('strong',c.change),' · ',el('code',`${c.stage} / ${c.name}`),el('div',`${c.type} · ${c.source}${seed} · ${c.before_status} (${c.before}) → ${c.after_status} (${c.after})`));
        if(c.diagnostic) row.append(el('div',c.diagnostic,'diagnostic')); output.append(row);
      }
      n+=40; if(n<diff.cases.length){const b=btn('Show more changes',()=>{b.remove();more();});output.append(b);}
    } more();
  }),output); return panel;
}
function renderResult(r) {
  const box=$('result'), intro=el('article'); box.replaceChildren(intro);
  intro.append(el('p',`${r.target === 'qemu'?'QNX 8.0 / QEMU':'Host (native)'} · ${r.id}`,'eyebrow'),el('h2',r.name),badge(r.status));
  if (r.error) intro.append(el('p',r.error));
  if (r.report) {
    const t=r.report.totals; intro.append(el('p',`${t.pass} passed · ${t.failure} failed · ${t.error} errors · ${t.skipped} skipped`,'metrics'));
    const links=el('div',null,'links'); for (const [p,n] of [['index.html','Offline report'],['summary.json','JSON'],['junit.xml','JUnit'],['plan.json','Executed plan']]) links.append(artifact(r.id,p,n)); intro.append(links);
    intro.append(comparison(r));
  }
  for (const s of r.stages) {
    const card=el('article'), row=el('div',null,'stage-line'); row.append(el('strong',s.id),badge(s.status)); card.append(row);
    if (s.reason) card.append(el('p',s.reason));
    if (s.log) {const links=el('div',null,'links'); links.append(artifact(r.id,s.log,'Log'));
      if (s.cases.length && s.log !== 'build.log') {
        links.append(artifact(r.id,`stages/${s.id}/junit.xml`,'Stage JUnit'));
        if(r.target==='qemu') links.append(artifact(r.id,`stages/${s.id}/serial.log`,'Guest serial'));
      } card.append(links);}
    if(s.cases.length) showCases(card,s,r.id,Boolean(r.report),r.can_replay!==false); box.append(card);
  }
  if (r.tail) box.append(el('h3','Latest runner output'),el('pre',r.tail));
}
async function watch() {
  clearTimeout(timer); const id=runID, generation=++viewGeneration;
  try {
    const r=await api('runs/'+encodeURIComponent(id));
    if(generation!==viewGeneration || currentPage!=='results') return;
    renderResult(r);
    if(['pending','building','running'].includes(r.status)) timer=setTimeout(()=>guard(watch),450);
    else await refresh();
  } catch(e) { if(generation===viewGeneration) { $('result').replaceChildren(); throw e; } }
}

$('target').onchange=()=>{inventory=[];$('tests').replaceChildren();$('discovery-hint').textContent='Read registrations from the selected target.'; guard(preview);};
$('runner').onchange=$('target').onchange;
for(const id of ['mode','workflow']) $(id).onchange=()=>guard(preview);
for(const [id,fn] of Object.entries({discover,launch,open:loadEditor,new:newDraft,save})) $(id).onclick=()=>guard(fn);
$('append').onclick=()=>{let n=draft.stages.length+1; while(draft.stages.some(s=>s.id==='stage-'+n)) n++; draft.stages.push({id:'stage-'+n}); dirty=true; renderEditor();};
for(const id of ['plan-name','slug']) $(id).oninput=()=>{dirty=true;};
$('history').onchange=()=>{location.hash='results/'+$('history').value;};
guard(async()=>{await refresh('release'); window.addEventListener('hashchange',()=>guard(navigate)); await navigate();});
