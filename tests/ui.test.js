// Run with node --test tests/ui.test.js. No network, browser, or npm packages required.
// Renderer and action contract tests. Browser interaction is checked separately.
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync}=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const code=readFileSync(path.join(__dirname,'../static/app.js'),'utf8').replace(/init\(\);\s*$/,'');
function setup() {
  const elements=new Map();
  const document={
    addEventListener(){},
    querySelectorAll(){return [];},
    querySelector(sel){
      if(!elements.has(sel)) elements.set(sel,{
        innerHTML:'',addEventListener(){},scrollIntoView(){},setAttribute(){},removeAttribute(){},
        close(){this.open=false;},showModal(){this.open=true;},classList:{add(){},remove(){}}
      });
      return elements.get(sel);
    }
  };
  const context=vm.createContext({document,URL,clearTimeout(){},setTimeout(){},window:{matchMedia:()=>({matches:false})}});
  const run=src=>vm.runInContext(src,context);
  run(code);
  const account={id:'001TEST00000000001',name:'Willow',street:'5 Oak Ave',city:'Akron',state:'OH',parent_id:'P',lifetime_revenue:300,outstanding_ar:4};
  const location={...account,url:'https://analyst-assessment-production.up.railway.app/communities/willow'};
  const proposal={id:'abc',kind:'update',account,location,status:'pending',evidence:['Same name.'],changes:{name:'New name'},confidence:'High'};
  context.fixture={mode:'practice',accounts:[account,{id:'P',name:'Parent'}],locations:[location],proposals:[proposal],contacts:[]};
  run('db=fixture;render()');
  return {context,run,proposal,html:sel=>document.querySelector(sel).innerHTML};
}
test('Renderer escapes malicious CRM text, notes and source links',()=>{
  const {run,proposal,html}=setup();
  const bad='<img src=x onerror="alert(1)">';
  proposal.location.name=bad;
  proposal.location.url='javascript:alert(1)';
  proposal.changes.name=bad;
  proposal.evidence=[bad];
  proposal.reason=bad;proposal.status='approved';
  run("go('activity')");
  assert.doesNotMatch(html('#items')+html('#detail'),/<img|href="javascript:/);
  assert.match(html('#detail'),/&lt;img/);
  assert.match(html('#detail'),/Reviewed changes/);
});
test('Only same-site HTTPS source URLs receive external links',()=>{
  const {run}=setup();
  assert.match(run('source(fixture.locations[0])'),/noopener noreferrer/);
  for (const url of ['https://fake.example','data:text/html,hi','https://x@analyst-assessment-production.up.railway.app/','http://analyst-assessment-production.up.railway.app','/']) {
    assert.equal(run('source({url:'+JSON.stringify(url)+'})'),'');
  }
});
test('Billing-protected and ambiguous records get distinct outcomes',()=>{
  const {run,proposal,html}=setup();
  proposal.kind='chow';run('detail()');
  assert.match(html('#detail'),/Preserve the billing account/);
  assert.match(html('#detail'),/\$300\.00/);assert.match(html('#detail'),/\$4\.00/);
  proposal.kind='ambiguous';proposal.changes={};run('detail()');
  assert.match(html('#detail'),/Hold for research/);assert.doesNotMatch(html('#detail'),/Approve change/);
  run("showModal('approve')");assert.match(html('#modal'),/local decision only/);
});
test('Search, change filters and activity use the intended snapshots',()=>{
  const {run,proposal,html}=setup();
  run("query='akron willow';list()");assert.match(html('#items'),/Willow/);
  run("filter='move';list()");assert.match(html('#items'),/No results/);
  proposal.changes={parent_id:'Q'};run('list()');assert.match(html('#items'),/Change parent/);
  proposal.status='rejected';run("go('queue')");assert.match(html('#detail'),/Review complete/);
  run("go('activity')");assert.match(html('#items'),/Rejected/);assert.doesNotMatch(html('#detail'),/data-action="approve"/);
});
test('No automatic write. Confirmation sends only ID, decision and note and handles repeat clicks',async()=>{
  const {run,context,proposal,html}=setup();
  const calls=[];
  context.fetch=async (url,params)=>{
    calls.push({url,body:JSON.parse(params.body)});
    proposal.status='approved';proposal.result={account_id:proposal.account.id};
    return {ok:true,json:async()=>context.fixture};
  };
  run("showModal('approve')");
  assert.equal(calls.length,0);
  await run("Promise.all([commit('approve','abc','confirmed'),commit('approve','abc','confirmed')])");
  assert.deepEqual(calls,[{url:'/decision',body:{id:'abc',decision:'approve',reason:'confirmed'}}]);
  assert.match(html('#notice'),/View account/);
});
test('A rejected write surfaces the server error and refreshes the snapshot',async()=>{
  const {run,context,html}=setup();
  const calls=[];
  context.fetch=async url=>{
    calls.push(url);return url==='/state'?{ok:true,json:async()=>context.fixture}:{ok:false,json:async()=>({error:'CRM evidence changed'})};
  };
  run("showModal('approve')");await run("commit('approve','abc','')");
  assert.deepEqual(calls,['/decision','/state']);
  assert.match(html('#notice'),/CRM evidence changed/);
  assert.match(html('#items'),/Willow/);
});
test('Saved ownership changes link to the new account and expose a verification receipt',()=>{
  const {run,context,proposal,html}=setup();
  proposal.kind='chow';proposal.status='approved';
  proposal.result={account_id:'new-id',verified_at:'2026-01-01'};
  context.fixture.accounts.push({id:'new-id',name:'Willow New'});
  run("go('activity')");
  assert.match(html('#detail'),/Verified by readback · new-id/);
  assert.match(html('#detail'),/data-id="new-id"/);
});
test('Review renders every supported classification without exposing a write control on a match',()=>{
  const {run,proposal,html}=setup();
  for(const [kind,changes] of Object.entries({create:{name:'Willow'},update:{name:'Willow'},duplicate:{status:'Inactive',duplicate_of_account:'P'},missing:{status:'Needs Review'},chow:{parent_id:'P'},ambiguous:{}})) {
    proposal.kind=kind;proposal.changes=changes;
    run("go('queue')");
    assert.match(html('#detail'),/data-action="approve"/);
    assert.match(html('#detail'),/data-action="reject"/);
    if(kind==='duplicate') assert.match(html('#detail'),/Retire the extra copy/);
    if(kind==='create') assert.match(html('#detail'),/New CRM account/);
  }
  proposal.kind='matched';proposal.status='matched';proposal.changes={};run("go('matched')");
  assert.match(html('#detail'),/No changes proposed/);
  assert.doesNotMatch(html('#detail'),/data-action="approve"|data-action="reject"/);
});
test('A rejection is explicit and an error record cannot be resubmitted',async()=>{
  const {run,context,proposal,html}=setup();
  let payload;
  context.fetch=async (url,params)=>{
    payload=JSON.parse(params.body);proposal.status='rejected';
    return {ok:true,json:async()=>context.fixture};
  };
  run("showModal('reject')");assert.match(html('#modal'),/CRM stays unchanged/);
  assert.equal(payload,undefined);
  await run("commit('reject','abc','address not verified')");
  assert.deepEqual(payload,{id:'abc',decision:'reject',reason:'address not verified'});
  proposal.status='error';proposal.result={stage:'created',account_id:'A100',error:'failed pointer'};
  run("go('queue')");
  assert.match(html('#detail'),/failed pointer/);assert.match(html('#detail'),/A100/);
  assert.doesNotMatch(html('#detail'),/data-action="approve"|data-action="reject"/);
});
test('Practice reset disappears in live mode. Current values and credentials are absent from decisions',()=>{
  const {run,context,html}=setup();
  assert.match(html('#header'),/Reset practice data/);
  context.fixture.mode='live';run('render()');
  assert.match(html('#header'),/Live CRM/);
  assert.doesNotMatch(html('#header'),/Reset practice data/);
  assert.doesNotMatch(code,/Authorization|BH_TOKEN|Bearer /);
});
test('Contact history, record ordering and pointer links stay human-readable',()=>{
  const {run,context,html}=setup();
  const a=context.fixture.accounts[0];a.chow_current_account='P';
  context.fixture.contacts=[{name:'Jess Lee',title:'Administrator',account_id:a.id,is_active:false}];
  run("go('accounts',fixture.accounts[0].id)");
  const out=html('#detail');
  assert.ok(out.indexOf('Account ID')<out.indexOf('Lifetime revenue'));
  assert.match(out,/Jess Lee/);assert.match(out,/Administrator · Inactive/);
  assert.match(out,/data-id="P"/);
});
test('An empty queue summarizes readbacks separately from holds and rejections',()=>{
  const {run,context,proposal,html}=setup();
  proposal.status='approved';proposal.result={verified_at:'2026-01-01'};
  context.fixture.proposals.push({...proposal,id:'held',kind:'ambiguous',changes:{},result:{local_only:true}},{...proposal,id:'refused',status:'rejected',result:{local_only:true}});
  run("go('queue')");
  assert.match(html('#detail'),/1 of 1 verified by readback/);
  assert.match(html('#detail'),/1<\/strong><span>Held for research/);
  assert.match(html('#detail'),/1<\/strong><span>Rejected/);
  assert.match(html('#list-pane'),/Recent decisions/);
  assert.doesNotMatch(html('#detail'),/data-action="approve"/);
});
