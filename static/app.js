'use strict';
// The server owns all proposal contents. Only a decision, note and opaque ID leave this page.
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const paths = {
  queue:'M4 5h16l2 10v4a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1v-4L4 5ZM2 14h6l1.5 3h5l1.5-3h6',
  accounts:'M4 21V4a1 1 0 0 1 1-1h9v18M14 9h6v12M2 21h20M8 7h2M8 11h2M8 15h2M17 13h.3M17 17h.3',
  activity:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2',
  sync:'M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6m-5 5a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  more:'M5 12h.05m6.95 0h.05M19 12h.05',
  down:'m6 9 6 6 6-6', next:'m9 6 6 6-6 6', prev:'m15 6-6 6 6 6',
  arrow:'M4 12h16m-6-6 6 6-6 6', back:'M20 12H4m6-6-6 6 6 6',
  phone:'M6 3H4a2 2 0 0 0-2 2c0 9 8 17 17 17a2 2 0 0 0 2-2v-3l-5-2-2 2a15 15 0 0 1-7-7l2-2-2-5Z',
  move:'M4 21V4h10v5M2 21h11M8 8h2M8 12h2M13 15h9l-3-3m3 3-3 3',
  update:'m15 5 4 4M4 20l5-1 12-12a1.4 1.4 0 0 0 0-2l-2-2a1.4 1.4 0 0 0-2 0L5 15l-1 5Z',
  create:'M12 5v14M5 12h14',
  duplicate:'M9 9h12v12H9zM5 15H3V3h12v2',
  chow:'M3 7h17m-4-4 4 4-4 4M21 17H4m4-4-4 4 4 4',
  missing:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM8 12h8',
  ambiguous:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM9 9a3 3 0 1 1 5 2.2c-1 .7-2 1.3-2 2.8m0 3h.01',
  pending:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2',
  decided:'M4 6h10m-10 6h6m-6 6h6m3-3 3 3 5-6',
  check:'m5 12 4 4L19 6', close:'m6 6 12 12M6 18 18 6',
  matched:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM8 12l3 3 5-6',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
  pin:'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 0 1 16 0Zm-5 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  external:'M14 4h6v6m0-6L10 14M10 5H4v15h15v-6',
  shield:'M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5l8-3ZM8 12l3 3 5-6',
  alert:'M12 8v5m0 3h.01M10.3 4.5a2 2 0 0 1 3.4 0l8.1 14a1.5 1.5 0 0 1-1.3 2.3h-17a1.5 1.5 0 0 1-1.3-2.3Z',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  keyboard:'M2 5h20v14H2zM6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8',
  note:'M5 3h14v12l-6 6H5zM13 21v-6h6M9 7h6M9 11h4',
  filters:'M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z'
};
paths.error=paths.alert; paths.approved=paths.matched; paths.rejected=paths.close;
const icon = key => `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${key==='more'?4:1.75}" stroke-linecap="round" stroke-linejoin="round" class="${key==='sync'?'spin':''}"><path d="${paths[key] || paths.note}"/></svg>`;
const logo = `<svg aria-hidden="true" viewBox="0 0 40 44" fill="none"><path d="M3 39V20a17 17 0 1 1 34 0v19Z" fill="#154e3f"/><path d="M20 40V16M20 30 10 21M20 26l9-9M20 35l11-10" stroke="#faf7ec" stroke-width="1.6" stroke-linecap="round"/><path d="M19 29c-7-1-10-4-10-10 5 0 10 4 10 10Zm2-4c0-5 4-9 9-10 0 6-4 10-9 10Zm0 10c0-5 5-9 11-11-1 7-5 10-11 11Z" fill="#faf7ec"/><circle cx="20" cy="11.4" r="3.1" fill="#f0b578"/></svg>`;
const kinds = {update:'Update details',chow:'Change of ownership',create:'New account',duplicate:'Duplicate',missing:'No longer listed',ambiguous:'Needs review',matched:'Matched'};
function category(p) {
  if(p.kind!=='update') return p.kind;
  const keys=Object.keys(p.changes || {});
  if(keys.includes('parent_id')) return 'move';
  if(keys.length===1 && keys[0]==='phone') return 'phone';
  if(keys.some(k=>['street','zip','state','city'].includes(k)) && !keys.includes('name')) return 'pin';
  return p.kind;
}
Object.assign(kinds,{move:'Change parent',phone:'Update phone',pin:'Correct address'});
const statuses = {pending:'Pending',approved:'Approved',rejected:'Rejected',matched:'Matched',error:'Write issue'};
const tabs = {queue:'Review queue',matched:'Matches',accounts:'CRM accounts',activity:'Activity'};
const headings = {queue:'Ownership review',matched:'Matched communities',accounts:'CRM accounts',activity:'Decision history'};
const fields = {id:'Account ID',name:'Account name',street:'Street',city:'City',zip:'ZIP code',state:'State',parent_id:'Parent company',status:'Status',note:'Note',care:'Care offerings',care_type:'Care type',care_offerings:'Care offerings',administrator:'Administrator',phone:'Phone',lifetime_revenue:'Lifetime revenue',outstanding_ar:'Outstanding AR',chow_current_account:'Current account',duplicate_of_account:'Duplicate of',created_at:'Created',updated_at:'Updated',url:'Source URL'};
const fieldLabel = key => fields[key] || key.replaceAll('_',' ').replace(/^./,s=>s.toUpperCase());
const present = v => v !== undefined && v !== null && v !== '';
const money = n => present(n) && Number.isFinite(Number(n)) ? new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2}).format(Number(n)) : 'Unknown';
const date = (s,short=false) => {
  if (!s || isNaN(Date.parse(s))) return 'Not yet synced';
  return new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',...(!short?{year:'numeric'}:{}),hour:'numeric',minute:'2-digit'}).format(new Date(s));
};
const mark = key => `<span class="mark ${Object.hasOwn(paths,key)?key:'note'}">${icon(key)}</span>`;
const pill = key => `<span class="pill ${Object.hasOwn(statuses,key)?key:''}">${esc(statuses[key] || key)}</span>`;
const title = p => p.location?.name || p.account?.name || p.title || p.name || String(p.id);
const locality = a => [a?.city,a?.state].filter(Boolean).join(', ');
const address = a => [[a?.street || a?.address,locality(a)].filter(Boolean).join(', '),a?.zip].filter(Boolean).join(' ');
const names = p => [p.name,p.id,p.street,p.city,p.state,p.zip,p.phone,p.administrator,p.care,p.status];
const findAccount = id => present(id) ? db.accounts.find(a=>String(a.id)===String(id)) : null;
const resultId = p => {
  const r=p.result;
  const ids=[r?.account_id,r?.new_account_id,r?.id,r?.account?.id,r?.new_account?.id,r,p.account?.id];
  return ids.find(id=>findAccount(id));
};
const accountButton = (id,label) => findAccount(id) ? `<button class="link" data-action="account" data-id="${esc(id)}">${esc(label)} ${icon('next')}</button>` : '';
const source = loc => {
  try {
    const url = new URL(loc?.url);
    if(url.origin==='https://analyst-assessment-production.up.railway.app' && !url.username && !url.password)
      return `<a class="link" href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">View website ${icon('external')}</a>`;
  } catch { /* A CRM-only item can have no website. */ }
  return '';
};
const dataText = v => typeof v==='object' && v!==null ? (Array.isArray(v) ? v.join(', ') : JSON.stringify(v)) : String(v ?? '');
function value(key,v,link=false) {
  if (!present(v)) return '<span class="null">Not set</span>';
  if (['lifetime_revenue','outstanding_ar'].includes(key)) return esc(money(v));
  if (['created_at','updated_at'].includes(key)) return esc(date(v));
  if (['parent_id','duplicate_of_account','chow_current_account'].includes(key)) {
    const account=findAccount(v);
    const name=account ? String(account.name).replace(/ \(Parent Account\)$/, '')+(key==='parent_id'?'':' · '+account.id) : String(v);
    return (link && accountButton(v,name)) || esc(name);
  }
  return esc(dataText(v));
}
// Keep review-critical fields in view even if the server serializes keys alphabetically.
function ordered(obj, order) {
  const rank=key=>order.includes(key)?order.indexOf(key):order.length;
  return Object.entries(obj || {}).sort(([a],[b])=>rank(a)-rank(b));
}
function records(obj) {
  const fields=['id','parent_id','phone','status','name','lifetime_revenue','outstanding_ar',
    'chow_current_account','duplicate_of_account','note','care','care_type','administrator','street','city','state','zip','url','updated_at'];
  return '<dl>'+ordered(obj,fields).map(([k,v])=>`<dt>${esc(fieldLabel(k))}</dt><dd>${value(k,v,true)}</dd>`).join('')+'</dl>';
}
let db, view='queue', selected=null, query='', filter='', visible=[], busy=false, toastTimer, action=null, returnTo=null;
const mobile = () => window.matchMedia('(max-width:760px)').matches;
const same = (a,b) => String(a)===String(b);
const isQueue = p=>p.status==='pending'||p.status==='error';
const isMatch = p=>p.status==='matched';
const isDecided = p=>p.status==='approved'||p.status==='rejected';
const practice = ()=>db.mode==='practice';
const modeLabel = ()=>practice()?'Practice':'Live CRM';
function collection() {
  switch (view) {
    case 'accounts': return [...db.accounts].sort((a,b)=>String(a.name).localeCompare(b.name));
    case 'matched': return db.proposals.filter(isMatch);
    case 'activity': return db.proposals.filter(p=>isDecided(p)||p.status==='error').sort((a,b)=>String(b.decided_at||'').localeCompare(a.decided_at||''));
    default: return db.proposals.filter(isQueue);
  }
}
function header() {
  $('#header').innerHTML=`<div class="shell"><button class="brand" data-view="queue" aria-label="Bellhaven home">${logo}Bellhaven</button>
  <nav aria-label="Main">${Object.entries(tabs).map(([k,v])=>`<button data-view="${k}" class="tab" ${view===k?'aria-current="page"':''}>${icon(k)}${v}</button>`).join('')}</nav>
  <div class="row tools"><span class="mode ${practice()?'practice':''}" title="${practice()?'Changes stay in this local practice copy.':'Approvals write to your Bellhaven sandbox.'}"><span class="dot"></span>${modeLabel()}</span>
  <button class="btn" id="sync" data-action="sync">${icon('sync')}Run sync</button>
  <div class="menu-wrap"><button class="iconbtn plain" data-action="menu" aria-label="More options" aria-expanded="false" aria-controls="menu">${icon('more')}</button>
  <div class="menu" id="menu" hidden><p class="small">Last sync · ${esc(date(db.synced,true))}</p>
  <button data-action="shortcuts">${icon('keyboard')}Keyboard shortcuts</button>
  <button data-action="export">${icon('download')}Export decisions</button>
  ${practice()?'<button data-action="reset">'+icon('sync')+'Reset practice data</button>':''}</div></div></div></div>`;
}
function metric(tab,key,label,count) {
  return `<button class="metric" data-view="${tab}">${mark(key)}<span><strong>${count}</strong><small>${label}</small></span></button>`;
}
function render(open=false) {
  header();
  const proposals=db.proposals;
  const stats = metric('queue','pending','To review',proposals.filter(isQueue).length)+metric('matched','matched','Matched',proposals.filter(isMatch).length)+metric('activity','decided','Decided',proposals.filter(isDecided).length);
  const total=collection();
  const finished=view==='queue' && !total.length && proposals.some(isDecided);
  const labels={queue:'Proposals',matched:'Matches',accounts:'Accounts',activity:'Decisions'};
  const opts=view==='queue' ? [...new Set(total.map(category))].map(k=>[k,kinds[k] || k]) :
      view==='matched' ? [...new Set(total.map(p=>p.location?.state).filter(Boolean))].sort().map(k=>[k,k]) :
      [...new Set(total.map(p=>p.status).filter(Boolean))].map(k=>[k,statuses[k] || k]);
  if (!opts.some(([k])=>k===filter)) filter='';
  const optLabel=view==='queue'?'All types':view==='matched'?'All states':'All statuses';
  $('#main').innerHTML=`<div class="page-top">
    <div><h1>${headings[view]}</h1><div class="subtitle"><span>${db.locations.length} communities</span><i class="sep"></i><span>${db.accounts.length} CRM accounts</span><i class="sep"></i><span>${db.synced?'Synced ':''}${esc(date(db.synced,true))}</span></div></div><div class="metrics">${stats}</div></div>
    <div id="workspace" class="${open?'opened':''}" tabindex="-1">
    <aside id="list-pane" aria-label="${labels[view]}">
    <div class="queue-head"><div class="row between"><h3 class="row">${labels[view]} <span id="count" class="count"></span></h3>
    <label class="filters ${filter?'active':''}">${icon('filters')}<select id="filter" aria-label="Filter ${labels[view].toLowerCase()}"><option value="">${optLabel}</option>${opts.map(([k,l])=>`<option value="${esc(k)}" ${k===filter?'selected':''}>${esc(l)}</option>`).join('')}</select>${icon('down')}</label></div>
    <label class="search">${icon('search')}<input id="query" type="search" autocomplete="off" value="${esc(query)}" placeholder="Search ${view==='accounts'?'accounts':'communities'}…" aria-label="Search by name, address or ID"><kbd aria-hidden="true">/</kbd></label></div>
    <div id="items"></div><div class="queue-foot"><span id="showing"></span><span><kbd>J</kbd><kbd>K</kbd> Navigate</span></div></aside>
    <article id="detail" aria-label="Selected record" tabindex="-1"></article></div>`;
  document.title=headings[view]+' · Bellhaven';
  if(finished) {summary();return;}
  list(true);
}
function summary() {
  const history=db.proposals.filter(isDecided).sort((a,b)=>String(b.decided_at||'').localeCompare(a.decided_at||''));
  const approved=history.filter(p=>p.status==='approved' && !isHold(p));
  const held=history.filter(p=>p.status==='approved' && isHold(p));
  const rejected=history.filter(p=>p.status==='rejected');
  const verified=approved.filter(p=>p.result?.verified_at);
  const outcomes=[
    ['approved','Approved',approved.length],['rejected','Rejected',rejected.length],['ambiguous','Held for research',held.length]
  ];
  const groups=[['update','Existing accounts updated'],['chow','Ownership changes with billing preserved'],['create','New listings added'],['duplicate','Duplicates retired'],['missing','Unlisted accounts flagged']];
  visible=[];selected=null;
  $('#workspace').classList.add('finished');$('#workspace').classList.remove('opened');
  $('#list-pane').innerHTML=`<div class="queue-head"><div class="row between"><h3>Recent decisions</h3><button class="link" data-view="activity">View all ${icon('next')}</button></div></div>
    <div id="items">${history.slice(0,12).map(p=>`<button class="item" data-action="decision" data-id="${esc(p.id)}">${mark(p.status==='approved' && isHold(p)?'ambiguous':p.status)}<span class="item-copy"><span class="item-title">${esc(title(p))}</span><span class="item-meta">${isHold(p)?(p.status==='approved'?'Held':'Dismissed'):statuses[p.status]}<b>·</b>${esc(kinds[category(p)])}</span></span>${icon('next')}</button>`).join('')}</div>`;
  $('#detail').innerHTML=`<div class="scroll"><div class="row summary-title">${mark('matched')}<div><h2>Review complete</h2><p>No proposals are waiting for a decision.</p></div></div>
    <section class="outcomes">${outcomes.map(([key,label,n])=>`<div><strong>${n}</strong><span>${label}</span></div>`).join('')}</section>
    <div class="section"><div class="section-head"><h3>${practice()?'Practice':'CRM'} changes</h3><span class="small">${verified.length} of ${approved.length} verified by readback</span></div>
    ${approved.length?groups.map(([kind,label])=>`<div class="row between result-count"><span>${label}</span><strong>${approved.filter(p=>p.kind===kind).length}</strong></div>`).join(''):'<p class="small">No changes were approved.</p>'}</div></div>
    <footer class="actions"><div class="row"><button class="btn" data-action="export">${icon('download')}Export decisions</button><button class="btn primary" data-view="activity">View activity ${icon('arrow')}</button></div></footer>`;
}
function list(keep=false) {
  const all=collection(), q=query.toLowerCase().trim().split(/\s+/);
  visible=all.filter(p=>{
    const key=view==='queue'?category(p):view==='matched'?p.location?.state:p.status;
    if(filter && key!==filter) return false;
    const a=view==='accounts'?p:p.account || {}, loc=p.location || {};
    const hay=[...names(a),...names(loc),p.title,p.reason,kinds[category(p)],p.id,findAccount(a.parent_id)?.name].join(' ').toLowerCase();
    return q.every(word=>hay.includes(word));
  });
  if(!keep || !visible.some(p=>same(p.id,selected))) selected=visible[0]?.id ?? null;
  $('#count').textContent=visible.length;
  $('#showing').textContent=`Showing ${visible.length} of ${all.length}`;
  $('#items').innerHTML=visible.map((p,i)=>{
    const a=p.location || p.account || p;
    const markKey=view==='accounts'?'accounts':view==='activity'||p.status==='error'?p.status:category(p);
    const desc=view==='accounts'?[p.status,p.id]:view==='activity'?[isHold(p)?(p.status==='approved'?'Held':'Dismissed'):statuses[p.status],kinds[category(p)]]:view==='matched'?[locality(a),p.account?.id]:[p.status==='error'?'Write issue':kinds[category(p)],locality(a)];
    const active=same(p.id,selected);
    return `<button data-index="${i}" class="item ${active?'chosen':''}" ${active?'aria-current="true"':''} title="${esc(title(p))}">${mark(markKey)}
      <span class="item-copy"><span class="item-title">${esc(title(p))}</span><span class="item-meta">${desc.filter(present).map(esc).join('<b>·</b>')}</span></span>${icon('next')}</button>`;
  }).join('') || (all.length ? empty('search','No results','Try another search or clear your filters.','clear','Clear filters') : empty('matched',view==='queue'?'Review complete':'No records',view==='queue'?'No pending proposals in this snapshot.':'No records are available here yet.'));
  detail();
  reveal();
}
function empty(key,label,copy,cmd='',button='') {
  return `<div class="empty">${mark(key)}<h3>${esc(label)}</h3><p>${esc(copy)}</p>${cmd?`<button class="btn" data-action="${cmd}">${esc(button)}</button>`:''}</div>`;
}
function reveal(){ $('#items .chosen')?.scrollIntoView({block:'nearest'}); }
function select(i,open=true) {
  if(!visible[i]) return;
  selected=visible[i].id;
  const prev=$('#items .chosen'), next=$('#items [data-index="'+i+'"]');
  prev?.classList.remove('chosen');prev?.removeAttribute('aria-current');
  next.classList.add('chosen');next.setAttribute('aria-current','true');
  if(open) $('#workspace').classList.add('opened');
  reveal(); detail();
  $('#announce').textContent=title(visible[i])+', '+(i+1)+' of '+visible.length;
  if(mobile() && open) $('#detail').focus({preventScroll:true});
}
const isHold = p => p.kind==='ambiguous' && !Object.keys(p.changes || {}).length;
const isNew = p => ['create','chow'].includes(p.kind);
const current = () => visible.find(p=>same(p.id,selected));
function changeTable(p) {
  const changes=ordered(p.changes,['parent_id','name','phone','street','city','state','zip','care_type','status','note']).filter(([k])=>!['parent_name','id'].includes(k));
  if (!changes.length) return '';
  const a=p.account || {};
  const rows=changes.map(([k,v])=>`<tr><th scope="row">${esc(fieldLabel(k))}</th><td>${p.kind==='create'?'—':value(k,a[k])}</td><td>${icon('arrow')}</td><td>${value(k,v,true)}</td></tr>`).join('');
  const label=p.kind==='chow'?'New account details':p.kind==='create'?'New CRM account':isDecided(p)?'Reviewed changes':'Proposed changes';
  return `<section class="section"><div class="section-head"><h3 class="row">${label} <span class="count">${changes.length}</span></h3>${accountButton(a.id,'View CRM account')}</div>
    <div class="diff"><table aria-label="${label}"><thead><tr><th scope="col">Field</th><th scope="col">${p.kind==='chow'?'Original account':isDecided(p)?'Before review':'Current CRM'}</th><th aria-label="to"></th><th scope="col">${isNew(p)?'New account':p.status==='approved'?'Approved':'Proposed'}</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}
function warning(p) {
  const a=p.account || {};
  if(isHold(p)) return `<div class="notice">${icon('ambiguous')}<div><strong>Research needed</strong><p>This identity is uncertain. Hold it for follow-up or dismiss it. Neither option changes the CRM.</p></div></div>`;
  if(p.kind==='duplicate') return `<div class="notice neutral">${icon('duplicate')}<div><strong>Retire the extra copy</strong><p>Mark ${esc(a.id)} inactive and link it to ${esc(p.changes.duplicate_of_account)}. Both records and their contacts stay in the CRM.</p></div></div>`;
  if(p.kind==='chow') return `<div class="notice">${icon('shield')}<div><strong>Preserve the billing account</strong><p>${esc(money(a.lifetime_revenue))} lifetime revenue · ${esc(money(a.outstanding_ar))} outstanding. Create a separate Bellhaven account and set only the original’s <strong>chow_current_account</strong> to its new ID.</p></div></div>`;
  if(p.kind==='update' && Object.hasOwn(p.changes || {},'parent_id'))
    return `<div class="notice neutral">${icon('shield')}<div><strong>Billing check</strong><p>${esc(money(a.lifetime_revenue))} lifetime revenue · ${esc(money(a.outstanding_ar))} outstanding. The existing account can move directly.</p></div></div>`;
  return '';
}
function contacts(account) {
  if(!account || !db.contacts?.length) return '';
  const linked=db.contacts.filter(c=>same(c.account_id,account.id));
  return '<details><summary>CRM contacts · '+linked.length+'</summary>'+
    (linked.length ? linked.map(c=>`<div class="contact-line"><strong>${esc(c.name)}</strong> · ${esc(c.title || 'No role listed')}${!c.is_active?' · Inactive':''}<p class="small">${esc([c.phone,c.email].filter(Boolean).join(' · '))}</p></div>`).join('') : '<p class="small">No contacts linked to this account.</p>')+'</details>';
}
function reviewed(p) {
  if(!isDecided(p) && p.status!=='error') return '';
  const ok=p.status==='approved', err=p.status==='error';
  const label=err?'Write needs attention':isHold(p)?(ok?'Held for research':'Dismissed'):statuses[p.status];
  return `<div class="notice ${err?'':ok?'success':'neutral'}">${icon(p.status)}<div><strong>${esc(label)}${p.decided_at?' · '+esc(date(p.decided_at)):''}</strong>
  ${p.reason?`<p>${esc(p.reason)}</p>`:''}
  ${err?`<p>${esc(p.error || p.result?.error || p.result?.message || 'Check the CRM record and sync before taking further action.')}</p>`:''}
  ${ok && !isHold(p) && p.result?.verified_at?`<p>Verified by readback · ${esc(resultId(p))}</p>`:''}
  ${err && p.result?.stage?`<p>Last step · ${esc(p.result.stage)}${p.result.account_id?' · '+esc(p.result.account_id):''}</p>`:''}
  ${ok && !isHold(p)?accountButton(resultId(p),'View saved account'):''}</div></div>`;
}
function evidence(p) {
  const lines=Array.isArray(p.evidence)?p.evidence:[p.evidence].filter(Boolean);
  if(!lines.length) return '';
  const caution=['ambiguous','missing'].includes(p.kind);
  const body=lines.map(s=>{
    const escaped=esc(dataText(s)).replace(/\b001[a-zA-Z0-9]{15}\b/g,id=>accountButton(id,id)||id);
    const review=/differ|confirm|other accounts|excluded|hold for|uncertain|inconclusive/i.test(dataText(s));
    const span=dataText(s).length>58;
    return `<li class="${span?'wide ':''}${review?'review-signal':''}">${icon(caution?'ambiguous':review?'alert':'matched')}<span>${escaped}</span></li>`;
  }).join('');
  const crmLink=!Object.keys(p.changes || {}).length?accountButton(p.account?.id,'View CRM account'):'';
  return `<section class="section"><div class="section-head"><h3>Matching evidence</h3>${crmLink}</div><ul class="checks ${caution?'caution':''} ${lines.length>=4?'multi':''}">${body}</ul></section>`;
}
function detail() {
  const p=current(), panel=$('#detail');
  if(!p) {
    panel.innerHTML=collection().length ? empty('search','No record selected','Clear the filters to see your records.','clear','Clear filters') :
      view==='queue' ? empty('matched','You’re caught up','See what was approved or rejected in Activity.','activity','View activity') :
      empty('note','Nothing to show yet','Select a proposal in the review queue to begin.','queue','Review queue');
    return;
  }
  const i=visible.indexOf(p), a=view==='accounts'?p:p.location || p.account || {};
  const pager=`<div class="pager"><span>${i+1} of ${visible.length}</span><button class="iconbtn" aria-label="Previous record" title="Previous (K)" data-action="prev" ${i===0?'disabled':''}>${icon('prev')}</button><button class="iconbtn" aria-label="Next record" title="Next (J)" data-action="next" ${i===visible.length-1?'disabled':''}>${icon('next')}</button></div>`;
  const confidence=String(p.confidence || '');
  const confidencePill=confidence ? `<span class="pill ${['high','medium','low'].includes(confidence.toLowerCase())?confidence.toLowerCase():''}">${icon('shield')}${esc(confidence)} confidence</span>` : '';
  const label=view==='accounts' ? mark('accounts')+'CRM account' : mark(category(p))+esc(kinds[category(p)] || p.kind);
  const intro=`<button class="link back" data-action="back">${icon('back')}Back to list</button>
    <div class="row between"><div class="titleline"><span class="kicker">${label}</span>${view==='accounts'?pill(p.status):confidencePill}</div>${pager}</div>
    <h2 class="title">${esc(title(p))}</h2>
    <div class="subline">${address(a)?`<span>${icon('pin')}${esc(address(a))}</span>`:''}${source(p.location)}</div>`;
  let body,actions='';
  if(view==='accounts') {
    body=`<section class="section"><div class="section-head"><h3>Account details</h3>${returnTo?'<button class="link" data-action="return">'+icon('back')+'Back to review</button>':''}</div>${records(Object.fromEntries(Object.entries(a).filter(([k])=>!['parent_name','created_by_candidate'].includes(k))))}</section>${contacts(a)}`;
  } else {
    const compare=(isNew(p) || Object.keys(p.changes || {}).length>4);
    body=reviewed(p)+warning(p)+(compare?evidence(p)+changeTable(p):changeTable(p)+evidence(p))+
      (p.location?`<details><summary>Website listing</summary>${records(p.location)}</details>`:'')+
      (p.account?`<details><summary>CRM record at review · ${esc(p.account.id)}</summary>${records(p.account)}</details>`:'')+contacts(p.account);
    if(p.status==='pending') {
      const hold=isHold(p);
      actions=`<footer class="actions"><span class="small">${icon('shield')}${hold?'Local decision only':practice()?'Practice copy only':'Writes only on approval'}</span><div class="row"><button class="btn" data-action="reject">${icon('close')}${hold?'Dismiss':'Reject'}</button><button class="btn primary" data-action="approve">${icon('check')}${hold?'Hold for research':'Approve change'}</button></div></footer>`;
    } else if(isDecided(p) || isMatch(p)) {
      const accountId=p.status==='approved'?resultId(p):p.account?.id;
      actions=`<footer class="actions"><span class="small">${icon('note')}${isMatch(p)?'No changes proposed':'Review complete'}</span>${accountButton(accountId,'View CRM account')}</footer>`;
    }
  }
  panel.innerHTML='<div class="scroll" tabindex="0">'+intro+body+'</div>'+actions;
}
function go(tab,id=null,clearReturn=true) {
  if(!Object.hasOwn(tabs,tab)) return;
  if(clearReturn) returnTo=null;
  view=tab;selected=id;filter=query='';render(present(id));
}
function toast(message,failed=false,id=null) {
  clearTimeout(toastTimer);
  const box=$('#notice');
  box.className=failed?'failure':'';
  box.innerHTML=icon(failed?'alert':'matched')+`<span>${esc(message)}</span>`+accountButton(id,'View account')+`<button class="iconbtn plain" aria-label="Dismiss message" data-action="hide">${icon('close')}</button>`;
  box.hidden=false;
  if(!failed) toastTimer=setTimeout(()=>box.hidden=true,6500);
}
async function request(path,payload) {
  const response=await fetch(path,payload===undefined ? {cache:'no-store'} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  let body;
  try {body=await response.json();} catch {throw Error('The local server returned an invalid response. Refresh to check the current state.');}
  if(!response.ok||body.error) throw Error(body.error || 'Request failed. Refresh before trying again.');
  if(!Array.isArray(body.accounts)||!Array.isArray(body.proposals)||!Array.isArray(body.locations)) throw Error('Incomplete review data. Refresh to reconnect.');
  return body;
}
function showModal(cmd) {
  const dialog=$('#modal'),p=current(), hold=p && isHold(p);
  let heading,copy,btn,key;
  if(cmd==='shortcuts') {
    heading='Keyboard shortcuts';key='keyboard';btn='Done';
    copy='<dl><dt><kbd>J</kbd> / <kbd>K</kbd></dt><dd>Next / previous record</dd><dt><kbd>/</kbd></dt><dd>Search the current list</dd><dt><kbd>Esc</kbd></dt><dd>Close a dialog or clear search</dd><dt><kbd>?</kbd></dt><dd>Show this guide</dd></dl>';
  } else if(cmd==='reset') {
    heading='Reset practice data?';btn='Reset practice';key='sync';
    copy='<p>This clears your practice decisions and restores the original practice records. Your live CRM is unaffected.</p>';
  } else {
    if(!p || p.status!=='pending' || view!=='queue') return;
    const yes=cmd==='approve';
    heading=hold?(yes?'Hold for research?':'Dismiss this finding?'):yes?'Approve this change?':'Reject this change?';
    btn=hold?(yes?'Hold for research':'Dismiss'):yes?'Confirm approval':'Confirm rejection';
    key=yes?'check':'close';
    const where=practice()?'your local practice copy':'the live sandbox CRM';
    const impact=hold?'This records a local decision only.':!yes?'The CRM stays unchanged. This proposal will stay out of the queue unless its evidence changes.':
      p.kind==='chow'?'This creates a new account in '+where+' and links the original billing account to it.':
      p.kind==='create'?'This creates an account in '+where+'.':
      'This saves the reviewed changes to '+where+'.';
    copy=`<p><strong>${esc(title(p))}</strong></p><p class="dialog-impact">${esc(impact)}</p><label for="reason">Decision note <span class="small">(optional)</span></label><textarea id="reason" maxlength="1000" placeholder="What led to this decision?"></textarea>`;
  }
  action={cmd,id:p?.id};
  dialog.innerHTML=`<div class="row between">${mark(key)}<button class="iconbtn plain" aria-label="Close dialog" data-action="cancel">${icon('close')}</button></div><h2 id="dialog-title">${heading}</h2>${copy}
  <div class="dialog-actions">${cmd==='shortcuts'?'':'<button class="btn" data-action="cancel">Cancel</button>'}<button data-action="confirm" class="btn ${cmd==='reject'||cmd==='reset'?'danger':'primary'}">${btn}</button></div>`;
  dialog.showModal();
}
async function commit(cmd,id,reason='') {
  if(busy) return;
  busy=true;
  $('#notice').hidden=true;
  const p=current(),i=visible.indexOf(p),other=visible[i+1] || visible[i-1];
  const isDecision=['approve','reject'].includes(cmd);
  const dialog=$('#modal');
  const buttons=[...document.querySelectorAll('button:not(:disabled),select,input,textarea')];
  buttons.forEach(b=>b.disabled=true);
  const target=cmd==='sync'?$('#sync'):$('#modal [data-action="confirm"]');
  const original=target.innerHTML;
  target.innerHTML=icon('sync')+(cmd==='sync'?'Syncing…':'Saving…');
  target.setAttribute('aria-busy','true');
  try {
    db=await request(isDecision?'/decision':'/'+cmd,isDecision?{id,decision:cmd,reason}:{});
    dialog.close();
    if(cmd==='reset') go('queue');
    else if(isDecision) {
      const saved=db.proposals.find(item=>same(item.id,id));
      selected=other?.id ?? null;
      render(!!other);
      if(saved?.status==='error') toast(saved.error || 'Write needs attention. Check Activity.',true);
      else if(cmd==='reject') toast(isHold(p)?'Finding dismissed.':'Rejected. No CRM changes made.');
      else if(isHold(p)) toast('Held for research. No CRM changes made.');
      else toast(practice()?'Saved to the practice copy.':'Approved and saved to the CRM.',false,resultId(saved || p));
    } else render(false);
    if(!isDecision) toast(cmd==='reset'?'Practice data restored.':`Sync complete. ${db.proposals.filter(isQueue).length} to review.`);
  } catch(e) {
    if(dialog.open) dialog.close();
    if(isDecision) {
      try {db=await request('/state');render(true);} catch { /* Keep the last good snapshot. */ }
    }
    toast(e.message || 'Could not reach the local server.',true);
  } finally {
    buttons.forEach(b=>b.disabled=false);
    target.innerHTML=original;target.removeAttribute('aria-busy');
    busy=false;
  }
}
function exportLog() {
  const decisions=db.proposals.filter(p=>isDecided(p)||p.status==='error');
  const data={mode:db.mode,synced:db.synced,exported_at:new Date().toISOString(),decisions};
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download='bellhaven-'+db.mode+'-decisions.json';a.click();
  setTimeout(()=>URL.revokeObjectURL(url),3000);
}
function menu(open=false) {
  if(!$('#menu')) return;
  $('#menu').hidden=!open;
  $('[data-action="menu"]').setAttribute('aria-expanded',String(open));
}
document.addEventListener('click', e=>{
  if(busy) return;
  const button=e.target.closest('button'),cmd=button?.dataset.action;
  if(cmd!=='menu') menu();
  if(!button || button.disabled) return;
  if(button.dataset.view) return go(button.dataset.view);
  if(button.dataset.index!==undefined) return select(Number(button.dataset.index));
  switch(cmd) {
    case 'prev': case 'next': return select(visible.indexOf(current())+(cmd==='next'?1:-1));
    case 'clear': query=filter='';return render();
    case 'back': $('#workspace').classList.remove('opened');$('#items .chosen')?.focus();return;
    case 'hide': $('#notice').hidden=true;return;
    case 'menu': return menu($('#menu').hidden);
    case 'cancel': return $('#modal').close();
    case 'export': return exportLog();
    case 'approve':case 'reject':case 'shortcuts':case 'reset':return showModal(cmd);
    case 'decision':return go('activity',button.dataset.id);
    case 'account':
      if(view!=='accounts') returnTo={view,selected,query,filter};
      $('#notice').hidden=true;return go('accounts',button.dataset.id,false);
    case 'return':
      if(returnTo) {({view,selected,query,filter}=returnTo);returnTo=null;render(true);}return;
    case 'confirm':
      if(!action || action.cmd==='shortcuts') return $('#modal').close();
      return commit(action.cmd,action.id,$('#reason')?.value.trim() || '');
    case 'sync': return commit('sync');
    case 'queue':case 'activity':return go(cmd);
    case 'retry': return init();
  }
});
$('#modal').addEventListener('cancel',e=>{if(busy)e.preventDefault();});
document.addEventListener('change',e=>{
  if(e.target.id==='filter') {filter=e.target.value;e.target.parentElement.classList.toggle('active',!!filter);list();}
});
document.addEventListener('input', e=>{
  if(e.target.id==='query') {query=e.target.value;list();}
});
document.addEventListener('keydown', e=>{
  if(!db || busy || e.metaKey||e.altKey||e.ctrlKey||$('#modal').open) return;
  if(e.key==='Escape') {
    menu();
    if(e.target.id==='query') {e.preventDefault();query='';e.target.value='';list();e.target.blur();}
    else if(mobile()) $('#workspace').classList.remove('opened');
    return;
  }
  if(e.target.matches('input,select,textarea')) return;
  if(e.key==='/' && $('#query')) {e.preventDefault();$('#workspace').classList.remove('opened');$('#query').focus();}
  if(e.key==='?') {e.preventDefault();showModal('shortcuts');}
  if(['j','k'].includes(e.key.toLowerCase())) {e.preventDefault();select(visible.indexOf(current())+(e.key.toLowerCase()==='j'?1:-1));}
});
async function init() {
  try {db=await request('/state');render();}
  catch(e) {$('#workspace').innerHTML=empty('alert','Couldn’t load the workspace',e.message,'retry','Try again');}
}
init();
