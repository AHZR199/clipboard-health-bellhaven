"""Single-machine review ledger. One lock covers preflight, remote work and readback."""
import os, json, fcntl, copy
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime,timezone
from matching import plan,parent,protected,TRACKED
from scraper import scrape

def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def save(path,obj):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w') as f:
        json.dump(obj,f,indent=2,ensure_ascii=False)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)

class Practice:
    def __init__(self,rows):
        self.rows={a['id']:copy.deepcopy(a) for a in rows}
    def all(self,resource='accounts'):
        return copy.deepcopy(list(self.rows.values())) if resource=='accounts' else []
    def get(self,pk): return copy.deepcopy(self.rows[pk])
    def patch(self,pk,fields): self.rows[pk].update(fields)
    def create(self,fields):
        pk='NEW-'+str(len(self.rows)+1)
        self.rows[pk]=dict(id=pk,lifetime_revenue=0,outstanding_ar=0,note='',duplicate_of_account=None,
                           chow_current_account=None) | fields
        return pk

class Engine:
    def __init__(self,root,api=None,namespace=''):
        self.root=Path(root)
        self.api=api
        self.mode='practice' if api is None else 'live'
        self.path=self.root/'data'/(self.mode+namespace+'.json')
        self.path.parent.mkdir(exist_ok=True)
    @contextmanager
    def lock(self):
        with self.path.with_suffix('.lock').open('a') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            yield
    def state(self):
        return json.loads(self.path.read_text()) if self.path.exists() else {}
    def fixture(self,k):
        return json.loads((self.root/'fixtures'/(k+'.json')).read_text())
    def reset(self):
        if self.api: raise ValueError('Only the practice workspace may reset.')
        with self.lock(): return self.refresh({})
    def sync(self):
        with self.lock(): return self.refresh(self.state())
    def refresh(self,old):
        live=self.api is not None
        loc=scrape() if live else self.fixture('locations')
        rows=self.api.all() if live else old.get('accounts') or self.fixture('accounts')
        contacts=self.api.all('contacts') if live else []
        history=[x for x in old.get('proposals',[]) if x['status'] not in ('matched','pending')]
        seen={x['id'] for x in history}
        unresolved={x['title'] for x in history if x['status']=='error'}
        fresh=[x for x in plan(loc,rows,contacts) if x['id'] not in seen and x['title'] not in unresolved]
        state=dict(mode=self.mode,synced=now(),locations=loc,accounts=rows,contacts=contacts,
                   proposals=fresh+history,parent_id=parent(rows))
        if live and not old: save(self.path.with_suffix('.baseline.json'),state)
        save(self.path,state)
        return state
    def decide(self,id,decision,reason=''):
        if decision not in ('approve','reject') or not isinstance(reason,str) or len(reason)>1500:
            raise ValueError('Choose approve or reject and limit the note to 1,500 characters.')
        with self.lock():
            s=self.state()
            p=next((x for x in s['proposals'] if x['id']==id),None)
            if not p or p['status']!='pending': raise ValueError('No pending proposal with this ID. Refresh the queue.')
            api=self.api or Practice(s['accounts'])
            p.update(reason=reason.strip(),decided_at=now())
            if decision=='reject' or p['kind']=='ambiguous':
                p.update(status='rejected' if decision=='reject' else 'approved',result={'local_only':True})
                save(self.path,s); return s
            a=p['account']; changes=p['changes']; kind=p['kind']
            pk=a and a['id']
            # Re-evaluate identities against fresh CRM rows before any change.
            rows=api.all()
            current=next((x for x in plan(s['locations'],rows,s['contacts']) if x['id']==id),None)
            if (not current or changes!=current['changes'] or current['kind']!=kind
                or (current['account'] or {}).get('id')!=pk or current['location']!=p['location']):
                raise ValueError('CRM evidence changed. Run sync and review again.')
            if a:
                actual=api.get(pk)
                if any(actual.get(k)!=a.get(k) for k in TRACKED):
                    raise ValueError('Account changed since review. Run sync first.')
                if 'parent_id' in changes and (kind=='chow')!=protected(actual):
                    raise ValueError('Billing rule changed. Run sync first.')
            if kind=='duplicate' and (changes['duplicate_of_account']==pk or
                    api.get(changes['duplicate_of_account'])['status']!='Active'):
                raise ValueError('Duplicate survivor is no longer active.')
            p.update(status='error',result={'stage':'approved, awaiting verification'})
            save(self.path,s) # Durable intent before the first write. Never blindly replay a POST.
            try:
                target=pk
                if kind in ('chow','create'):
                    target=api.create(changes)
                    if not target or target in {r['id'] for r in rows}: raise ValueError('Unexpected create ID.')
                    p['result'].update(stage='created',account_id=target)
                    save(self.path,s)
                else:
                    api.patch(pk,changes)
                verified=api.get(target)
                if verified.get('id')!=target or any(verified.get(k)!=v for k,v in changes.items()):
                    raise ValueError('Readback differs from the approved fields.')
                if kind in ('chow','create'):
                    if any(verified.get(k)!=0 for k in ('lifetime_revenue','outstanding_ar')):
                        raise ValueError('New account has unexpected billing amounts.')
                elif any(verified.get(k)!=a.get(k) for k in TRACKED if k not in changes):
                    raise ValueError('An unapproved account field changed. Inspect the CRM.')
                updated={target:verified}
                if kind=='chow':
                    before=api.get(pk)
                    if any(before.get(k)!=a.get(k) for k in TRACKED):
                        raise ValueError('Old account changed during creation. Inspect the new record.')
                    api.patch(pk,{'chow_current_account':target})
                    after=api.get(pk)
                    if after.get('id')!=pk or after.get('chow_current_account')!=target or any(
                        after.get(k)!=a.get(k) for k in TRACKED if k!='chow_current_account'):
                        raise ValueError('Ownership pointer or protected record failed verification.')
                    updated[pk]=after
                s['accounts']=[updated.pop(r['id'],r) for r in s['accounts']]+list(updated.values())
                p.update(status='approved',result={'account_id':target,'stage':'verified','verified_at':now()})
            except Exception as e:
                p['result']['error']=str(e)[:450]
                save(self.path,s)
                raise RuntimeError('Write requires reconciliation. Inspect CRM before retrying. '+str(e)) from e
            save(self.path,s)
            return s
