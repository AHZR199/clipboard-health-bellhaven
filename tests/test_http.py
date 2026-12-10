"""End-to-end Flask request tests using the local, disposable practice database."""
import tempfile
from pathlib import Path
from shutil import copytree
import unittest
from unittest.mock import Mock

from engine import Engine
from server import build


class LocalWebTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        copytree(Path(__file__).resolve().parents[1] / 'fixtures', self.root / 'fixtures')
        self.engine = Engine(self.root)
        self.initial = self.engine.sync()
        self.client = build(self.engine).test_client()
        self.item = next(p for p in self.initial['proposals'] if p['kind']=='update')
        self.body = dict(id=self.item['id'], decision='approve', reason='Reviewed in practice')
        self.same = {'Origin':'http://localhost', 'Sec-Fetch-Site':'same-origin'}

    def test_page_assets_and_state_are_local_and_uncached(self):
        for url in ('/', '/static/style.css', '/static/app.js', '/state'):
            with self.subTest(url=url), self.client.get(url) as r:
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.headers['Cache-Control'], 'no-store')
                self.assertIn("frame-ancestors 'none'", r.headers['Content-Security-Policy'])
                self.assertEqual(r.headers['X-Frame-Options'], 'DENY')
        self.assertEqual(self.client.get('/state').get_json(), self.initial)

    def test_cross_origin_or_missing_origin_never_writes(self):
        for headers in ({}, {'Origin':'https://example.invalid'}, dict(self.same, Origin='http://localhost:8080'),
                        {'Origin':'http://localhost', 'Sec-Fetch-Site':'cross-site'}):
            with self.subTest(headers=headers):
                result = self.client.post('/decision', json=self.body, headers=headers)
                self.assertEqual(result.status_code, 403)
        self.assertEqual(self.initial, self.engine.state())

    def test_reject_rebinding_and_get_mutation_attempts(self):
        self.assertEqual(self.client.get('/state', headers={'Host':'example.invalid'}).status_code, 400)
        for path in ('/decision','/sync','/reset'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code,405)
        self.assertEqual(self.initial,self.engine.state())

    def test_no_client_supplied_edits_or_account_ids(self):
        for field in ('changes', 'parent_id', 'account', 'account_id', 'status', 'kind', 'api_url'):
            with self.subTest(field=field):
                r = self.client.post('/decision', json={**self.body,field:'override'}, headers=self.same)
                self.assertEqual(r.status_code,400)
        self.assertEqual(self.initial,self.engine.state())

    def test_invalid_input_does_not_consume_proposals(self):
        for payload in ([], {}, dict(self.body,decision='skip'), dict(self.body, reason='x'*1501),
                        dict(self.body,reason=['bad']), dict(self.body,id='no such ID')):
            with self.subTest(payload=str(payload)[:80]):
                r = self.client.post('/decision', json=payload, headers=self.same)
                self.assertIn(r.status_code, (400,409))
                self.assertIn('error', r.get_json())
        self.assertEqual(self.client.post('/decision', data=self.body, headers=self.same).status_code,403)
        self.assertEqual(self.initial,self.engine.state())

    def test_approve_then_resubmit_sync_and_reset(self):
        post = lambda url, data:self.client.post(url, json=data, headers=self.same)
        result = post('/decision',self.body)
        self.assertEqual(result.status_code,200)
        item_id = self.item['id']
        def find(r):
            return next(p for p in r.get_json()['proposals'] if p['id']==item_id)
        self.assertEqual(find(result)['status'],'approved')
        self.assertEqual(find(result)['reason'],self.body['reason'])
        self.assertEqual(post('/decision',self.body).status_code,409)
        self.assertEqual(find(post('/sync',{}))['status'],'approved')
        self.assertEqual(find(post('/reset',{}))['status'],'pending')

    def test_live_reset_cannot_reach_the_api(self):
        fake = Mock()
        client = build(Engine(self.root, fake)).test_client()
        r = client.post('/reset',json={},headers=self.same)
        self.assertEqual(r.status_code,409)
        self.assertEqual(fake.method_calls,[])

    def test_data_and_source_files_are_not_served(self):
        for path in ('/engine.py', '/data/practice.json', '/static/../data/practice.json',
                     '/static/%2e%2e/engine.py', '/fixtures/accounts.json'):
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (404, 405))
