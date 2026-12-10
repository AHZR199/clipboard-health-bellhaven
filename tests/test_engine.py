"""Exercise the real decision engine against an isolated, inspectable CRM double.

Each test gets a new data directory. No live snapshots, credentials or sockets are used.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine import Engine

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class RecordingCRM:
    """A GET returns a copy. Mutating the response can't accidentally change the CRM."""
    def __init__(self, rows):
        self.rows = {row['id']: deepcopy(row) for row in rows}
        self.reads = []
        self.writes = []

    def all(self, resource="accounts"):
        self.reads.append(("list", resource))
        if resource == "contacts":
            return []
        if resource != "accounts":
            raise AssertionError(resource)
        return deepcopy(list(self.rows.values()))

    def get(self, pk):
        self.reads.append(("get", pk))
        return deepcopy(self.rows[pk])

    def patch(self, pk, fields):
        self.writes.append(("patch", pk, deepcopy(fields)))
        self.rows[pk].update(deepcopy(fields))

    def create(self, fields):
        pk = f"NEW-{len(self.rows)}"
        self.writes.append(("create", pk, deepcopy(fields)))
        self.rows[pk] = dict(status="Active", lifetime_revenue=0, outstanding_ar=0,
                             duplicate_of_account=None, chow_current_account=None, note="")
        self.rows[pk].update(deepcopy(fields), id=pk)
        return pk


def proposal(state, kind, account=None, status="pending"):
    return next(p for p in state["proposals"] if p["kind"] == kind and
                (not account or p["account"]["id"] == account) and p["status"] == status)


def pending_ids(state):
    return [p["id"] for p in state["proposals"] if p["status"] == "pending"]


class ReviewEngineTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        copytree(FIXTURES, self.root / 'fixtures')
        (self.root / 'data').mkdir()
        self.locations = json.loads((FIXTURES / 'locations.json').read_text())
        self.accounts = json.loads((FIXTURES / 'accounts.json').read_text())
        self.crm = RecordingCRM(self.accounts)
        # A tied duplicate requires corroboration to identify the surviving account.
        self.crm.rows['F005']['phone'] = self.locations[4]['phone']
        website = patch('engine.scrape', side_effect=lambda: deepcopy(self.locations))
        self.addCleanup(website.stop)
        self.fetch = website.start()
        self.engine = Engine(self.root, self.crm)
        self.start = self.engine.sync()

    def attempt(self, pid, decision='approve', engine=None):
        """Safety tests check observable effects even if the API reports a conflict."""
        try:
            return (engine or self.engine).decide(pid, decision, 'Second review')
        except (ValueError, RuntimeError, KeyError, OSError):
            return None

    def test_read_only_sync_preserves_queue_and_source_data(self):
        initial = deepcopy(self.crm.rows)
        self.assertTrue(pending_ids(self.start))
        self.assertEqual(pending_ids(self.start), pending_ids(self.engine.sync()))
        self.assertEqual(self.crm.rows, initial)
        self.assertEqual(self.crm.writes, [])

    def test_rejected_item_survives_restart_and_cannot_be_approved(self):
        p = proposal(self.start, 'update', 'F001')
        reason = 'Wait for confirmation from the site.'
        result = self.engine.decide(p['id'], 'reject', reason)
        self.assertNotIn(p['id'], pending_ids(result))
        restarted = Engine(self.root, self.crm)
        result = restarted.sync()
        rejected = [item for item in result['proposals'] if item['id'] == p['id']]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]['status'], 'rejected')
        self.assertEqual(rejected[0]['reason'], reason)
        self.assertTrue(rejected[0]['decided_at'])
        self.attempt(p['id'], engine=restarted)
        self.assertEqual(self.crm.writes, [])

    def test_changed_evidence_after_rejection_opens_fresh_proposal(self):
        p = proposal(self.start, 'update', 'F001')
        self.engine.decide(p['id'], 'reject', 'Await current balance')
        self.crm.rows['F001']['outstanding_ar'] = 100
        changed = self.engine.sync()
        updated = proposal(changed, 'chow', 'F001')
        self.assertNotEqual(updated['id'], p['id'])
        self.assertNotIn(p['id'], pending_ids(changed))
        self.assertEqual(self.crm.writes, [])

    def test_paid_account_moves_once_without_billing_edits(self):
        p = proposal(self.start, 'update', 'F001')
        before = deepcopy(self.crm.rows['F001'])
        self.engine.decide(p['id'], 'approve', 'Final invoice settled')
        self.assertEqual(self.crm.writes, [('patch', 'F001', {'parent_id': 'P1'})])
        self.assertEqual(self.crm.rows['F001'], dict(before, parent_id='P1'))
        self.assertNotIn(p['id'], pending_ids(self.engine.sync()))
        self.attempt(p['id'])
        self.assertEqual(len(self.crm.writes), 1)

    def test_outstanding_without_revenue_can_move_directly(self):
        self.crm.rows['F007']['outstanding_ar'] = 20
        p = proposal(self.engine.sync(), 'update', 'F007')
        self.engine.decide(p['id'], 'approve', 'No lifetime revenue')
        self.assertEqual(self.crm.writes, [('patch', 'F007', {'parent_id': 'P1'})])

    def test_chow_creates_then_links_and_preserves_every_other_field(self):
        p = proposal(self.start, 'chow', 'F002')
        old = deepcopy(self.crm.rows['F002'])
        self.engine.decide(p['id'], 'approve', 'Keep the original invoice open')
        create, link = self.crm.writes
        self.assertEqual(create[0], 'create')
        new_id = create[1]
        self.assertEqual(self.crm.rows[new_id]['parent_id'], 'P1')
        self.assertEqual(self.crm.rows[new_id]['lifetime_revenue'], 0)
        self.assertEqual(self.crm.rows[new_id]['outstanding_ar'], 0)
        self.assertEqual(link, ('patch', 'F002', {'chow_current_account': new_id}))
        self.assertEqual(self.crm.rows['F002'], dict(old, chow_current_account=new_id))
        self.assertIn(('get', new_id), self.crm.reads)
        self.assertIn(('get', 'F002'), self.crm.reads)
        self.attempt(p['id'])
        result = self.engine.sync()
        self.assertEqual(len(self.crm.writes), 2)
        self.assertFalse(any(item['status']=='pending' and item['title']==p['title']
                             for item in result['proposals']))

    def test_duplicate_inactivates_only_the_losing_account(self):
        p = proposal(self.start, 'duplicate', 'F105')
        survivor = deepcopy(self.crm.rows['F005'])
        self.engine.decide(p['id'], 'approve', 'Phone confirms established account')
        self.assertEqual(self.crm.writes, [('patch', 'F105', {
            'duplicate_of_account': 'F005', 'status': 'Inactive'})])
        self.assertEqual(self.crm.rows['F005'], survivor)
        self.assertFalse(any(item['kind']=='duplicate' and item['status']=='pending'
                             for item in self.engine.sync()['proposals']))

    def test_website_absence_keeps_parent_and_existing_note(self):
        p = proposal(self.start, 'missing', 'F202')
        prior = deepcopy(self.crm.rows['F202'])
        self.engine.decide(p['id'], 'approve', 'Request ownership confirmation')
        self.assertEqual(set(self.crm.writes[0][2]), {'status', 'note'})
        row = self.crm.rows['F202']
        self.assertIn(prior['note'], row['note'])
        self.assertEqual(row['status'], 'Needs Review')
        self.assertEqual(prior['parent_id'], row['parent_id'])
        self.assertNotIn(p['id'], pending_ids(self.engine.sync()))

    def test_ambiguous_hold_does_not_edit_any_account(self):
        p = proposal(self.start, 'ambiguous', 'F006')
        self.engine.decide(p['id'], 'approve', 'Request building number')
        self.assertEqual(self.crm.writes, [])
        self.assertNotIn(p['id'], pending_ids(self.engine.sync()))

    def test_unknown_action_unknown_id_and_match_cannot_write(self):
        p = proposal(self.start, 'update', 'F001')
        self.attempt(p['id'], 'force')
        self.attempt('not-a-proposal')
        self.attempt(proposal(self.start, 'matched', status='matched')['id'])
        self.assertEqual(self.crm.writes, [])
        self.assertIn(p['id'], pending_ids(self.engine.state()))

    def test_new_balance_blocks_stale_direct_reparent(self):
        p = proposal(self.start, 'update', 'F001')
        self.crm.rows['F001']['outstanding_ar'] = 77
        self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])
        self.assertEqual(self.crm.rows['F001']['parent_id'], 'P2')

    def test_concurrent_edit_blocks_stale_rename(self):
        p = proposal(self.start, 'update', 'F003')
        self.crm.rows['F003']['name'] = 'Local correction during review'
        self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])
        self.assertEqual(self.crm.rows['F003']['name'], 'Local correction during review')

    def test_new_match_between_sync_and_approval_prevents_duplicate_create(self):
        p = proposal(self.start, 'create')
        self.crm.create(p['changes'])
        self.crm.writes.clear()
        self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])

    def test_two_reviewers_can_only_create_one_record(self):
        p = proposal(self.start, 'create')
        other = Engine(self.root, self.crm)
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(self.attempt, p['id'], 'approve', instance)
                        for instance in (self.engine, other)]
            for future in attempts:
                future.result(timeout=10)
        self.assertEqual([op[0] for op in self.crm.writes], ['create'])
        self.assertNotIn(p['id'], pending_ids(self.engine.sync()))

    def test_failed_site_refresh_does_not_publish_partial_state(self):
        self.fetch.side_effect = ValueError('Incomplete crawl')
        with self.assertRaises((ValueError, RuntimeError)):
            self.engine.sync()
        self.assertEqual(pending_ids(self.engine.state()), pending_ids(self.start))
        self.assertEqual(self.crm.writes, [])

    def test_unknown_post_outcome_is_not_retried_blindly(self):
        p = proposal(self.start, 'create')
        actual_create = self.crm.create
        def ambiguous_response(fields):
            actual_create(fields)
            raise RuntimeError('Network timeout after committing')
        with patch.object(self.crm, 'create', side_effect=ambiguous_response):
            self.attempt(p['id'])
        self.attempt(p['id'], engine=Engine(self.root, self.crm))
        self.engine.sync()
        self.assertEqual([op[0] for op in self.crm.writes], ['create'])

    def test_link_failure_never_duplicates_the_new_account_on_replay(self):
        p = proposal(self.start, 'chow', 'F002')
        before = deepcopy(self.crm.rows['F002'])
        with patch.object(self.crm, 'patch', side_effect=RuntimeError('Link unavailable')):
            self.attempt(p['id'])
        self.assertEqual(self.crm.rows['F002'], before)
        self.assertEqual([op[0] for op in self.crm.writes], ['create'])
        self.attempt(p['id'], engine=Engine(self.root, self.crm))
        self.assertEqual(sum(op[0] == 'create' for op in self.crm.writes), 1)
        self.assertEqual(self.crm.rows['F002']['parent_id'], before['parent_id'])
        self.assertEqual(self.crm.rows['F002']['outstanding_ar'], before['outstanding_ar'])

    def test_failed_readback_cannot_report_verified_success(self):
        p = proposal(self.start, 'update', 'F001')
        with patch.object(self.crm, 'patch', return_value=None):
            self.attempt(p['id'])
        record = [item for item in self.engine.state()['proposals'] if item['id']==p['id']]
        self.assertTrue(record)
        self.assertNotEqual(record[0]['status'], 'approved')

    def test_practice_state_and_decisions_are_isolated(self):
        practice = Engine(self.root)
        p = proposal(practice.sync(), 'update', 'F001')
        practice.decide(p['id'], 'approve', 'Rehearsal')
        self.assertNotIn(p['id'], pending_ids(practice.sync()))
        self.assertIn(p['id'], pending_ids(self.engine.state()))
        self.assertEqual(self.crm.writes, [])
        self.assertEqual(self.crm.rows['F001']['parent_id'], 'P2')

    def test_reset_is_practice_only_and_restores_original_proposal(self):
        with self.assertRaises(ValueError):
            self.engine.reset()
        practice = Engine(self.root)
        p = proposal(practice.sync(), 'update', 'F001')
        practice.decide(p['id'], 'reject')
        self.assertNotIn(p['id'], pending_ids(practice.state()))
        self.assertIn(p['id'], pending_ids(practice.reset()))
        self.assertEqual(self.crm.writes, [])

    def test_unverified_chow_create_does_not_link_wrong_account(self):
        p = proposal(self.start, 'chow', 'F002')
        before = deepcopy(self.crm.rows['F002'])
        real_create = self.crm.create
        def bad_insert(fields):
            return real_create(dict(fields, parent_id='P2'))
        with patch.object(self.crm, 'create', side_effect=bad_insert):
            self.attempt(p['id'])
        self.assertEqual(self.crm.rows['F002'], before)
        self.assertEqual([op[0] for op in self.crm.writes], ['create'])
        item = proposal(self.engine.state(), 'chow', 'F002', 'error')
        self.assertEqual(item['result']['account_id'], self.crm.writes[0][1])

    def test_stale_old_account_after_creation_blocks_chow_pointer(self):
        p = proposal(self.start, 'chow', 'F002')
        real_create = self.crm.create
        def concurrent_update(fields):
            pk = real_create(fields)
            self.crm.rows['F002']['outstanding_ar'] = 0
            return pk
        with patch.object(self.crm, 'create', side_effect=concurrent_update):
            self.attempt(p['id'])
        self.assertEqual([op[0] for op in self.crm.writes], ['create'])
        self.assertIsNone(self.crm.rows['F002']['chow_current_account'])
        self.assertEqual(self.crm.rows['F002']['parent_id'], 'P2')
        error = proposal(self.engine.sync(), 'chow', 'F002', 'error')
        self.assertEqual(error['result']['account_id'], self.crm.writes[0][1])

    def test_superseded_duplicate_survivor_blocks_inactivation(self):
        p = proposal(self.start, 'duplicate', 'F105')
        self.crm.rows['F005']['status'] = 'Inactive'
        self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])
        self.assertEqual(self.crm.rows['F105']['status'], 'Active')

    def test_untrusted_modified_payload_is_replanned_before_writing(self):
        state = self.engine.state()
        p = proposal(state, 'update', 'F001')
        p['changes']['outstanding_ar'] = 999
        self.engine.path.write_text(json.dumps(state))
        self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])

    def test_cannot_reuse_existing_id_to_replace_old_chow(self):
        p = proposal(self.start, 'chow', 'F002')
        with patch.object(self.crm, 'create', return_value='F002'):
            self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])
        self.assertEqual(self.crm.rows['F002']['parent_id'], 'P2')
        self.assertEqual(proposal(self.engine.state(), 'chow', 'F002', 'error')['id'], p['id'])

    def test_transplanting_a_different_target_is_rejected(self):
        state = self.engine.state()
        p = proposal(state, 'update', 'F001')
        p['account'] = self.crm.get('F003')
        self.engine.path.write_text(json.dumps(state))
        self.attempt(p['id'])
        self.assertEqual(self.crm.writes, [])

    def test_unexpected_financial_side_effect_is_not_verified(self):
        p = proposal(self.start, 'update', 'F001')
        original = self.crm.patch
        def bad_patch(pk, fields):
            original(pk, fields)
            self.crm.rows[pk]['lifetime_revenue'] = 0
        with patch.object(self.crm, 'patch', side_effect=bad_patch):
            self.attempt(p['id'])
        self.assertIn('unapproved', proposal(self.engine.state(), 'update', 'F001','error')['result']['error'])

    def test_new_account_must_not_inherit_receivables(self):
        p = proposal(self.start, 'chow', 'F002')
        create = self.crm.create
        def charged(fields):
            new_id = create(fields)
            self.crm.rows[new_id]['outstanding_ar'] = 3750
            return new_id
        with patch.object(self.crm, 'create', side_effect=charged):
            self.attempt(p['id'])
        self.assertEqual([w[0] for w in self.crm.writes], ['create'])
        self.assertIsNone(self.crm.get('F002')['chow_current_account'])
        self.assertIn('billing', proposal(self.engine.state(), 'chow', 'F002','error')['result']['error'])
