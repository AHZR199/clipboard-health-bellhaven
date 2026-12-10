"""Deterministic identity evidence, followed by a separate write policy."""
import hashlib, json, re
from decimal import Decimal, InvalidOperation

ALIASES = dict(avenue='ave',street='st',lane='ln',drive='dr',road='rd',boulevard='blvd',
               west='w',east='e',north='n',south='s',northwest='nw',northeast='ne',
               southwest='sw',southeast='se',pike='pk',court='ct',highway='hwy',place='pl')
CARE = {'Short-Term Rehabilitation & Nursing':'Skilled Nursing',
        'Assisted Living':'Assisted Living','Memory Support':'Memory Care'}
TRACKED=('name','street','city','state','zip','phone','parent_id','status','note','lifetime_revenue',
         'outstanding_ar','duplicate_of_account','chow_current_account','care_type')

def norm(s):
    return ' '.join(re.findall(r'[a-z0-9]+',str(s or '').lower()))

def street(s):
    return ' '.join(ALIASES.get(x,x) for x in norm(s).split())

def phone(s):
    return re.sub(r'\D','',s or '')[-10:]

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]

def parent(accounts):
    ids=[a['id'] for a in accounts if norm(a['name']) in
         ('bellhaven senior living parent account','bellhaven senior living') and not a.get('parent_id')]
    if len(ids)!=1: raise ValueError('Expected exactly one Bellhaven parent. Check parent records.')
    return ids[0]

def protected(a):
    try:
        rev,ar=[Decimal(str(a.get(k))) for k in ('lifetime_revenue','outstanding_ar')]
        if not rev.is_finite() or not ar.is_finite() or rev<0: raise ValueError
        return rev>0 and ar>0
    except (InvalidOperation,ValueError):
        raise ValueError('Billing values unavailable or invalid. Verify with billing before moving this account.')

def new_fields(l,pid):
    d={k:l[k] for k in ('name','street','city','state','zip','phone') if l.get(k)}
    services=l['care'].split(', ')
    d.update(parent_id=pid,status='Active',care_type=CARE[services[0]])
    if len(services)>1: d['note']='Additional care listed by Bellhaven: '+', '.join(services[1:])+'.'
    return d

def candidate(l,a,admins,pid):
    same_state=norm(a['state'])==norm(l['state'])
    city=same_state and norm(a['city'])==norm(l['city'])
    postal=same_state and str(a['zip'])[:5]==str(l['zip'])[:5]
    name=norm(a['name'])==norm(l['name'])
    addr=street(a['street'])==street(l['street']) and (city or postal)
    tel=bool(phone(l.get('phone'))) and phone(a.get('phone'))==phone(l.get('phone'))
    admin=norm(l.get('administrator')) in admins.get(a['id'],set())
    if not (addr or ((city or postal) and (name or tel or admin))): return None
    reasons=[]
    if addr: reasons.append('Street matches after normalization in '+l['city']+', '+l['state']+'.')
    if postal: reasons.append('ZIP matches '+str(l['zip'])+'.')
    if name: reasons.append('Community name matches the CRM.')
    if tel: reasons.append('The published phone matches this account.')
    if admin: reasons.append(l['administrator']+' is an active CRM contact here.')
    if a['parent_id']==pid: reasons.append('Already linked to Bellhaven Senior Living.')
    # Ranking breaks evidence ties only when an independent signal distinguishes a winner.
    score=5*addr+4*tel+4*admin+3*name+2*(a['parent_id']==pid)+postal
    return (score,a,addr,name,tel,admin,reasons)

def plan(locations,accounts,contacts=()):
    pid=parent(accounts)
    admins={}
    for c in contacts:
        if c.get('is_active') and c.get('name'):
            admins.setdefault(c['account_id'],set()).add(norm(c['name']))
    pool=[a for a in accounts if a['id']!=pid and not a.get('chow_current_account')
          and not a.get('duplicate_of_account') and not a['name'].endswith('(Parent Account)')]
    out=[]; seen=set()
    def add(kind,l,a,changes,why,confidence='High',candidates=None):
        source={k:a.get(k) for k in TRACKED} if a else {}
        key=fingerprint([kind,l,a and a['id'],source,changes,candidates or []])
        out.append(dict(id=key,kind=kind,title=(l or a)['name'],location=l,account=a,changes=changes,
                    evidence=why,confidence=confidence,status='matched' if kind=='matched' else 'pending',
                    reason='',decided_at=None,result=None,candidates=candidates or []))
    for l in locations:
        group=sorted((x for a in pool if (x:=candidate(l,a,admins,pid))),key=lambda x:(-x[0],x[1]['id']))
        if not group:
            why=['No matching street, phone, administrator or exact name within this city or ZIP.']
            for a in pool:
                if norm(a['name'])==norm(l['name']) or (a['city']==l['city'] and a['state']==l['state']):
                    why.append(f"Excluded {a['name']} at {a['street']}, {a['city']}, {a['state']} {a['zip']}.")
            add('create',l,None,new_fields(l,pid),why,'Medium')
            continue
        score,a,addr,name,tel,admin,why=group[0]
        if a['id'] in seen: raise ValueError('One account matched multiple listings. Check website identities.')
        seen.update(x[1]['id'] for x in group)
        others=group[1:]
        if (others and score-others[0][0]<2) or not (addr or (name and (tel or admin))) or a.get('status')=='Inactive':
            add('ambiguous',l,a,{},['Hold for operator confirmation. No CRM fields will change.']+
                [f"{x[1]['name']} · {x[1]['id']} · {x[1].get('parent_name') or 'No recorded parent'}" for x in group],
                'Low',[x[1]['id'] for x in group])
            continue
        if others: why.append('Other accounts at this address: '+', '.join(x[1]['name']+' ('+x[1]['id']+')' for x in others)+'.')
        changes={}
        if a['name']!=l['name']: changes['name']=l['name']
        if not addr:
            changes['street']=l['street']
            why.append('The CRM stores a billing address. Confirm that the public street can replace the mailing address.')
        for k in ('zip','city','state'):
            if norm(a[k])!=norm(l[k]): changes[k]=l[k]
        if a.get('phone') is not None and l.get('phone') and not tel:
            changes['phone']=l['phone']
            why.append('Public phone differs from the account phone.')
        kind='update' if changes else 'matched'
        if a['parent_id']!=pid:
            if protected(a):
                kind='chow'; changes=new_fields(l,pid)
                why.append('Revenue and open receivables are both positive. Create a new account and set only chow_current_account on the old one.')
            else:
                kind='update'; changes['parent_id']=pid
                why.append('No revenue history or no open receivables. The existing account can move directly.')
        add(kind,l,a,changes,why,'High' if addr and (tel or name or admin) else 'Medium')
        for _,b,same,exact,_,_,_ in others:
            if same and exact and name and b['parent_id']==pid and a['parent_id']==pid and b['status']=='Active':
                add('duplicate',l,b,{'duplicate_of_account':a['id'],'status':'Inactive'},
                    [f"Same name and normalized address as {a['id']}.",
                     *['Survivor evidence · '+line for line in why[:6] if not line.startswith('Other accounts')],
                     'Keep the better corroborated account. Preserve the losing record and its contacts.'])
    for a in sorted(pool,key=lambda a:a['id']):
        if a['parent_id']==pid and a['id'] not in seen and a.get('status')=='Active':
            note='No corresponding Bellhaven website listing. Confirm ownership with the operator before changing the parent.'
            add('missing',None,a,{'status':'Needs Review','note':((a.get('note') or '').strip()+' '+note).strip()},
                [f"Checked all {len(locations)} listings including homepage-only communities.",
                 'Absence alone does not establish a sale or closure. Keep the current parent and billing history.'],'Medium')
    return out
