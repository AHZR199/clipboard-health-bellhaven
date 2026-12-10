"""Negative controls for the independent field-by-field audit."""
import json, unittest
from pathlib import Path
from audit import verify
from matching import plan

class AuditTest(unittest.TestCase):
    def setUp(self):
        fixtures = Path(__file__).resolve().parents[1] / 'fixtures'
        loc = json.loads((fixtures/'locations.json').read_text())[0]
        rows = json.loads((fixtures/'accounts.json').read_text())
        accounts = [r for r in rows if r['id'] in ('P1','P2','F001')]
        for a in accounts:
            a.update(updated_at='before')
        self.start = dict(locations=[loc], accounts=accounts, contacts=[dict(contact_id='c1')],
                          parent_id='P1', proposals=plan([loc],accounts))
        self.end = json.loads(json.dumps(self.start))
        self.end['proposals'][0].update(status='rejected',result={'local_only':True})

    def test_unmodified_rejected_case(self):
        self.assertEqual(verify(self.start,self.end)['rejected'],1)

    def test_catches_unapproved_patch(self):
        self.end['accounts'][-1]['outstanding_ar'] = 9
        with self.assertRaisesRegex(ValueError,'Unapproved'): verify(self.start,self.end)

    def test_catches_lost_or_created_account(self):
        for new in [self.end['accounts'][:-1],self.end['accounts']+[dict(id='X')]]:
            with self.assertRaises(ValueError): verify(self.start,dict(self.end,accounts=new))

    def test_catches_changed_contact(self):
        self.end['contacts'][0]['phone']='001'
        with self.assertRaisesRegex(ValueError,'Contact'): verify(self.start,self.end)

    def test_catches_lost_decision(self):
        self.end['proposals']=[]
        with self.assertRaisesRegex(ValueError,'Lost decision'): verify(self.start,self.end)
