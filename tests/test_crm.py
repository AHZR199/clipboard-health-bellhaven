"""Network-free contract tests for the CRM adapter."""
from unittest import TestCase
from unittest.mock import Mock, call, patch

import requests

from crm import CRM, BASE, pack, unpack


def response(status, payload=None):
    return Mock(status_code=status, text='mock response', json=Mock(return_value=payload))


class AdapterTest(TestCase):
    def setUp(self):
        self.api = CRM("test-only")
        self.addCleanup(self.api.session.close)
        self.request = Mock()
        self.api.session.request = self.request
        clock = patch("crm.time.sleep")
        self.addCleanup(clock.stop)
        self.sleep = clock.start()

    def test_field_mapping_and_billing_fields_are_read_only(self):
        row = dict(street="12 E Bay St", city="Salem", state="OH", zip="01234")
        body = pack(row)
        self.assertEqual(body, {'billing_'+k:v for k,v in row.items()})
        self.assertEqual(unpack(dict(body, account_id='A')), dict(row, id='A'))
        for field in ('id', 'account_id', 'updated_at', 'lifetime_revenue', 'outstanding_ar',
                      'created_by_candidate', 'unknown'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.api.patch('A', {field: 'test'})
        self.request.assert_not_called()

    def test_get_authenticates_only_to_sandbox_and_disables_redirects(self):
        self.request.return_value = response(200, {'data': {'account_id': 'A'}})
        self.assertEqual(self.api.get('A'), {'id':'A'})
        self.assertEqual(self.api.session.headers['Authorization'], 'Bearer test-only')
        args, kwargs = self.request.call_args
        self.assertEqual(args, ('GET', BASE+'/api/v1/accounts/A'))
        self.assertFalse(kwargs['allow_redirects'])
        self.assertTrue(kwargs['timeout'])

    def test_pagination_fetches_remaining_page_and_preserves_leading_zero(self):
        rows = [dict(account_id=str(n), billing_zip='01234') for n in range(51)]
        self.request.side_effect = [response(200, dict(page=1, total=51, data=rows[:50])),
                                    response(200, dict(page=2, total=51, data=rows[50:]))]
        returned = self.api.all()
        self.assertEqual(len(returned), 51)
        self.assertEqual(returned[-1], {'id':'50', 'zip':'01234'})
        self.assertEqual([c.kwargs['params'] for c in self.request.call_args_list],
                         [{'page':1, 'page_size':50}, {'page':2, 'page_size':50}])

    def test_contact_account_foreign_keys_are_not_renamed(self):
        contacts = [{'contact_id':'C1', 'account_id':'A1'}, {'contact_id':'C2', 'account_id':'A1'}]
        self.request.return_value = response(200, dict(page=1, total=2, data=contacts))
        self.assertEqual(self.api.all('contacts'), contacts)

    def test_duplicate_shifted_or_incomplete_pages_fail_closed(self):
        a, b = {'account_id':'A'}, {'account_id':'B'}
        page = dict(page=1, total=2, data=[a])
        for bad in (dict(page=2,total=2,data=[a]), dict(page=1,total=2,data=[b]),
                    dict(page=2,total=3,data=[b]), dict(page=2,total=2,data=[]),
                    dict(page=2,total=2,data=[a,b])):
            self.request.side_effect = [response(200,page),response(200,bad)]
            with self.subTest(second=bad), self.assertRaises(ValueError):
                self.api.all()

    def test_get_transient_failure_recovers_with_bounded_backoff(self):
        self.request.side_effect = [response(429), requests.Timeout(), response(503),
                                    response(200, {'account_id':'B'})]
        self.assertEqual(self.api.get('B'), {'id':'B'})
        self.assertEqual(self.sleep.call_args_list, [call(1), call(2), call(4)])
        self.assertEqual(self.request.call_count, 4)

    def test_get_timeout_is_bounded(self):
        self.request.side_effect = requests.Timeout()
        with self.assertRaises(RuntimeError):
            self.api.get('B')
        self.assertEqual(self.request.call_count, 4)
        self.assertEqual(self.sleep.call_count, 3)

    def test_authorization_and_redirects_fail_without_retries(self):
        for code in (301, 307, 401, 403, 404, 422):
            self.request.reset_mock()
            self.request.return_value = response(code)
            with self.subTest(code=code), self.assertRaises(RuntimeError):
                self.api.get('B')
            self.request.assert_called_once()
        self.sleep.assert_not_called()

    def test_post_and_patch_have_no_automatic_retry(self):
        for op in (lambda:self.api.create({'name':'Fresh'}), lambda:self.api.patch('A', {'name':'Updated'})):
            for error in (requests.Timeout(), requests.ConnectionError(), response(429), response(503)):
                self.request.reset_mock()
                self.request.side_effect = [error]
                with self.subTest(error=error), self.assertRaises(RuntimeError):
                    op()
                self.request.assert_called_once()
        self.sleep.assert_not_called()

    def test_create_and_patch_use_crm_field_names_and_encoded_ids(self):
        self.request.side_effect = [response(201, {'account_id':'K'}), response(200,{})]
        self.assertEqual(self.api.create({'street':'1 Hill', 'parent_id':'P1'}),'K')
        self.api.patch('A/B', {'zip':'01010'})
        created, patched = self.request.call_args_list
        self.assertEqual(created.kwargs['json'], {'billing_street':'1 Hill','parent_id':'P1'})
        self.assertEqual(patched.kwargs['json'], {'billing_zip':'01010'})
        self.assertTrue(patched.args[1].endswith('/accounts/A%2FB'))
