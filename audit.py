"""Reconcile the saved before/after files against the approval ledger. No network I/O."""
import argparse, json
from pathlib import Path
from collections import Counter
from decimal import Decimal
from matching import protected,plan

def require(test, message):
    if not test: raise ValueError(message)

def indexed(rows,key):
    result={row[key]:row for row in rows}
    require(len(rows)==len(result),'Duplicate identifiers: '+key)
    return result

def verify(start,end):
    before=indexed(start['accounts'],'id')
    after=indexed(end['accounts'],'id')
    require(before.keys()<=after.keys(),'A historical account is missing.')
    require(start['parent_id']==end['parent_id'],'Parent identity changed.')
    require(start['locations']==end['locations'],'Website changed during review. Inspect separately.')
    require(indexed(start['contacts'],'contact_id')==indexed(end['contacts'],'contact_id'),'Contact data changed.')
    proposed=indexed(start['proposals'],'id')
    ledger=indexed(end['proposals'],'id')
    approved={}; created=set(); reasons=Counter(); protected_ids=[]
    for pk,p in ledger.items():
        if p['status']=='matched': continue
        require(p['status'] in ('approved','rejected'),'Pending or unresolved decision: '+p['title'])
        require(pk in proposed and all(p[k]==proposed[pk][k] for k in ('changes','kind','account','location')),
                'Decision differs from the original review: '+pk)
        if p['status']=='rejected' or p['kind']=='ambiguous':
            reasons['rejected' if p['status']=='rejected' else 'held']+=1
            require(p['result'].get('local_only') and not p['result'].get('account_id'),'Local decision has remote receipt.')
            continue
        reasons['verified']+=1
        require(p['result']['stage']=='verified','Unverified approval')
        target=p['result']['account_id']
        fields=p['changes']
        require(all(after[target].get(k)==v for k,v in fields.items()),'Approved fields differ on '+target)
        if p['kind'] in ('chow','create'):
            require(target not in before and target not in created,'Reused successor')
            created.add(target)
            require(after[target]['parent_id']==end['parent_id'],'Wrong new parent')
            require(all(Decimal(str(after[target][k]))==0 for k in ('lifetime_revenue','outstanding_ar')),
                    'New account carries billing amounts.')
        if p['kind']=='chow':
            old=p['account']['id']
            require(protected(before[old]),'Unnecessary protected transfer')
            approved[old]={'chow_current_account':target}
            protected_ids.append(old)
        elif p['kind']!='create':
            require(target==p['account']['id'],'Wrong PATCH target')
            if 'parent_id' in fields: require(not protected(before[target]),'Protected reparent')
            if p['kind']=='duplicate':
                winner=fields['duplicate_of_account']
                require(winner!=target and after[winner]['status']=='Active' and fields['status']=='Inactive','Invalid duplicate')
            approved[target]=fields
    require(set(after)-set(before)==created,'Unexpected new account.')
    for pk,row in before.items():
        expected=dict(row,**approved.get(pk,{}))
        if pk in approved:
            expected['updated_at']=after[pk]['updated_at']
            if 'parent_id' in approved[pk]:
                expected['parent_name']=after[expected['parent_id']]['name']
        require(expected==after[pk],'Unapproved field difference on '+pk)
    require({k for k,p in proposed.items() if p['status']=='pending'}<=set(ledger),'Lost decision.')
    repeated=plan(end['locations'],end['accounts'],end['contacts'])
    require(all(p['kind']=='matched' or p['id'] in ledger for p in repeated),'A rerun would reopen work.')
    return dict(before=len(before),after=len(after),contacts_unchanged=len(end['contacts']),
        untouched_accounts=len(before)-len(approved),creates=len(created),patches=len(approved),
        protected_transfers=len(protected_ids),protected_ar=sum(before[k]['outstanding_ar'] for k in protected_ids),
        protected_revenue=sum(before[k]['lifetime_revenue'] for k in protected_ids),
        current_matches=sum(p['kind']=='matched' for p in repeated),**reasons)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger',nargs='?',type=Path,help='Path to a live ledger next to its .baseline.json')
    path=parser.parse_args().ledger
    if not path:
        files=[p for p in Path('data').glob('live-*.json') if '.baseline.' not in p.name]
        if len(files)!=1: parser.error('Specify the ledger file for the assessment run.')
        path=files[0]
    report=verify(json.loads(path.with_suffix('.baseline.json').read_text()),json.loads(path.read_text()))
    print(json.dumps(report,indent=2))
