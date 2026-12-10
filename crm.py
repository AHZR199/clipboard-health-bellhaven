"""Translate between the sandbox API and the reviewer's data model."""
import requests, time
from urllib.parse import quote
from scraper import BASE

FIELDS = {'street':'billing_street','city':'billing_city','state':'billing_state','zip':'billing_zip','id':'account_id'}
WRITABLE = {'name','street','city','state','zip','phone','care_type','parent_id','status','note','duplicate_of_account','chow_current_account'}

def unpack(row):
    keys={v:k for k,v in FIELDS.items()}
    return {keys.get(k,k):v for k,v in row.items()}

def pack(changes):
    if set(changes)-WRITABLE: raise ValueError("Refusing unknown or protected CRM fields.")
    return {FIELDS.get(k,k):v for k,v in changes.items()}

class CRM:
    def __init__(self,token):
        self.session=requests.Session()
        self.session.headers.update({'Authorization':'Bearer '+token})
    def request(self,method,path,**kwargs):
        attempts=4 if method=='GET' else 1
        for i in range(attempts):
            try:
                r=self.session.request(method,BASE+'/api/v1/'+path,timeout=(6,25),allow_redirects=False,**kwargs)
                if 200<=r.status_code<300: return r.json()
                if r.status_code not in (429,500,502,503,504) or i+1==attempts:
                    raise RuntimeError(f'{method} {path} returned {r.status_code}. '+r.text[:300])
            except (requests.Timeout,requests.ConnectionError):
                if i+1==attempts: raise RuntimeError(f'{method} {path} failed. Check connectivity and verify CRM state.')
            time.sleep(2**i)
    def all(self,resource='accounts'):
        result=[]; total=None
        for page in range(1,101):
            obj=self.request('GET',resource,params={'page':page,'page_size':50})
            if total is None: total=obj['total']
            if total!=obj['total'] or obj['page']!=page: raise ValueError('CRM pagination shifted. Run again.')
            result.extend(obj['data'])
            if len(result)>=total or not obj['data']: break
        key='account_id' if resource=='accounts' else 'contact_id'
        if not total or len(result)!=total or len({x[key] for x in result})!=total:
            raise ValueError('Incomplete CRM snapshot. Check page totals and identifiers.')
        return [unpack(x) for x in result] if resource=='accounts' else result
    def get(self,pk):
        r=self.request('GET','accounts/'+quote(str(pk),safe=''))
        return unpack(r.get('data',r))
    def create(self,fields):
        r=self.request('POST','accounts',json=pack(fields))
        return unpack(r.get('data',r))['id']
    def patch(self,pk,fields):
        self.request('PATCH','accounts/'+quote(str(pk),safe=''),json=pack(fields))
