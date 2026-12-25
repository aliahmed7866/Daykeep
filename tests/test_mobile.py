"""Exercise the exact in-process bridge used by the standalone Android app."""
import base64
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from daykeep import mobile
from daykeep.db import Repository


class MobileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.environment = patch.dict(os.environ, {}, clear=False)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.directory = Path(self.temporary.name) / 'data'
        result = json.loads(mobile.initialize(str(self.directory)))
        self.assertEqual(result['status'], 200)
        self.repo = Repository(self.directory)

    def call(self, method, path, payload=None):
        return json.loads(mobile.dispatch(method, path, json.dumps(payload or {})))

    def item(self, **extra):
        result = self.call('POST', '/api/items', {'kind': 'bill', 'title': 'Phone bill', 'due_date': '2027-01-31', 'amount_minor': 999, **extra})
        self.assertEqual(result['status'], 201, result)
        return result['body']

    def upload(self):
        result = self.call('POST', '/api/documents', {'filename': 'bill.txt', 'content_base64': base64.b64encode(b'Broadband renewal\nDue by 2027-03-02\nTotal GBP 29.99').decode()})
        self.assertEqual(result['status'], 201, result)
        return result['body']

    def test_undo_preserves_month_end_and_does_not_erase_a_later_payment(self):
        item = self.item(recurrence='monthly')
        path = '/api/items/' + item['id']
        def record():
            return self.call('POST', path + '/complete')['body']['last_completion_id']
        first, second = record(), record()
        self.assertEqual(self.call('POST', path + '/undo', {'completion_id': first})['status'], 409)
        result = self.call('POST', path + '/undo', {'completion_id': second})
        self.assertEqual(result['body']['due_date'], '2027-02-28')
        self.assertEqual(result['body']['anchor_day'], 31)
        self.assertEqual([event['id'] for event in self.repo.list('history')], [first])
        self.assertEqual(self.call('POST', path + '/undo', {'completion_id': second})['status'], 409)
        self.assertEqual(self.call('POST', path + '/complete')['body']['due_date'], '2027-03-31')

    def test_undo_cannot_cross_records_or_undo_an_edit(self):
        item = self.item()
        path = '/api/items/' + item['id']
        other = '/api/items/' + self.item()['id']
        event = self.call('POST', path + '/complete')['body']['last_completion_id']
        self.assertEqual(self.call('POST', other + '/undo', {'completion_id': event})['status'], 409)
        self.call('PATCH', path, {'title': 'Already reviewed'})
        self.assertEqual(self.call('POST', path + '/undo', {'completion_id': event})['status'], 409)
        self.assertEqual(self.repo.get('items', item['id'])['title'], 'Already reviewed')
        self.assertEqual(len(self.repo.list('history')), 1)

    def test_undo_restores_snoozed_reminder_and_link_after_reload(self):
        doc = self.upload()
        item = self.item(kind='task', document_id=doc['id'])
        path = '/api/items/' + item['id']
        snooze = self.call('POST', path + '/snooze', {'preset': 'hour', 'expected_due_date': item['due_date']})['body']
        event = self.call('POST', path + '/complete')['body']['last_completion_id']
        mobile.initialize(str(self.directory))
        result = self.call('POST', path + '/undo', {'completion_id': event})['body']
        self.assertEqual(result['status'], 'active')
        self.assertEqual(result['document_id'], doc['id'])
        self.assertEqual(result['snoozed_until'], snooze['snoozed_until'])
        self.assertNotIn('last_completion_id', result)
        self.assertEqual(self.repo.list('history'), [])

    def test_retry_cannot_pay_two_occurrences(self):
        identifier = self.item(recurrence='monthly')['id']
        url = '/api/items/' + identifier + '/complete'
        request = {'expected_due_date': '2027-01-31'}
        self.assertEqual(self.call('POST', url, request)['status'], 200)
        self.assertEqual(self.call('POST', url, request)['status'], 409)
        self.assertEqual(len(self.repo.list('history')), 1)
        self.assertEqual(self.repo.get('items', identifier)['due_date'], '2027-02-28')

    def test_snooze_overdue_survives_restart_and_only_alerts_once(self):
        from daykeep.automation import due_reminders
        due = '2026-03-25'
        item = self.item(due_date=due, recurrence='monthly')
        now = datetime(2026, 3, 28, 22, 30, tzinfo=timezone.utc)
        due_reminders(self.repo, now)
        original = self.repo.list('notifications')[0]
        snoozed = self.repo.snooze_item(item['id'], {'preset':'tomorrow', 'expected_due_date':due}, now)
        self.assertEqual(snoozed['snoozed_until'], '2026-03-29T08:00:00+00:00')
        self.assertEqual(snoozed['due_date'], due)
        self.assertIsNone(json.loads(mobile.pending_notification(original['id'])))
        after = Repository(self.directory)
        until = datetime.fromisoformat(snoozed['snoozed_until'])
        due_reminders(after, until-timedelta(seconds=1))
        self.assertEqual(len(after.list('notifications')), 1)
        due_reminders(after, until)
        due_reminders(after, until+timedelta(days=1))
        self.assertEqual(len(after.list('notifications')), 2)
        followup = after.list('notifications')[0]
        self.assertEqual(json.loads(mobile.pending_notification(followup['id']))['due_date'], due)
        self.assertFalse(after.list('history'))
        result = after.complete_item(item['id'], {'expected_due_date':due})
        self.assertNotIn('snoozed_until', result)
        self.assertEqual(result['due_date'], '2026-04-25')
        self.assertIsNone(json.loads(mobile.pending_notification(followup['id'])))

    def test_snooze_api_rejects_stale_occurrence_and_reschedule_cancels_followup(self):
        from daykeep.automation import due_reminders
        item = self.item(due_date='2099-12-31')
        url = '/api/items/' + item['id']
        request = {'expected_due_date':item['due_date'], 'preset':'hour'}
        self.assertEqual(self.call('POST', url+'/snooze', {**request,'expected_due_date':'2025-01-01'})['status'],409)
        self.assertEqual(self.call('POST', url+'/snooze', {**request,'preset':'bad'})['status'],422)
        snoozed = self.call('POST', url+'/snooze',request)['body']
        target = datetime.fromisoformat(snoozed['snoozed_until'])
        self.assertTrue(3500 < (target-datetime.now(timezone.utc)).total_seconds() <= 3600)
        self.assertEqual(self.call('PATCH',url,{'title':'New title'})['body']['snoozed_until'],snoozed['snoozed_until'])
        due_reminders(self.repo, target)
        self.assertEqual(len(self.repo.list('notifications')),1)
        self.assertNotIn('snoozed_until',self.call('PATCH',url,{'due_date':'2099-12-30'})['body'])
        due_reminders(self.repo,target+timedelta(hours=1))
        self.assertEqual(len(self.repo.list('notifications')),1)
        self.assertEqual(mobile._pending(self.repo),[])
        self.call('PATCH',url,{'confirmed':False})
        self.assertEqual(self.call('POST',url+'/snooze',{**request,'expected_due_date':'2099-12-30'})['status'],409)

    def test_notification_button_handles_delivered_repeated_and_outdated_actions(self):
        due = '2026-03-29'
        item = self.item(due_date=due)
        prefix = f"due:{item['id']}:{due}:"
        first = self.repo.notify('Bill','Due',item_id=item['id'],dedupe_key=prefix+'1')
        latest = self.repo.notify('Bill','Due now',item_id=item['id'],dedupe_key=prefix+'0')
        json.loads(mobile.ack_notification(latest['id']))
        self.assertIsNone(json.loads(mobile.snooze_notification(first['id'])))
        result = json.loads(mobile.snooze_notification(latest['id']))
        self.assertEqual(result['id'],item['id'])
        self.assertEqual(self.repo.get('items',item['id'])['due_date'],due)
        self.assertIsNone(json.loads(mobile.snooze_notification(latest['id'])))
        another = self.repo.notify('Bill','Later',item_id=item['id'],dedupe_key=prefix+'overdue')
        self.repo.complete_item(item['id'],{'expected_due_date':due})
        self.assertIsNone(json.loads(mobile.snooze_notification(another['id'])))

    def test_backup_restores_snooze_and_original_deadline(self):
        item = self.item()
        record = self.call('POST','/api/items/'+item['id']+'/snooze',{'preset':'tomorrow','expected_due_date':item['due_date']})['body']
        backup = json.loads(mobile.export_file('/api/backup'))
        external = Path(self.temporary.name)/'snooze.zip'
        external.write_bytes(Path(backup['path']).read_bytes())
        self.call('DELETE','/api/items/'+item['id'])
        self.assertEqual(json.loads(mobile.restore_backup_file(str(external)))['status'],200)
        self.assertEqual(Repository(self.directory).get('items',item['id']),record)

    def test_file_receipt_without_reminder_and_return_to_review(self):
        document = self.upload()
        url = '/api/documents/' + document['id'] + '/review'
        for value in [True, False]:
            self.assertEqual(self.call('POST', url, {'reviewed': value})['body']['reviewed'], value)
            self.assertEqual(self.call('GET', '/api/state')['body']['documents'][0]['reviewed'], value)
        self.assertEqual(self.repo.list('items'), [])

    def test_only_latest_current_deadline_is_pending(self):
        item = self.item()
        def note(stage):
            return self.repo.notify('Phone', 'Due', item_id=item['id'], dedupe_key=f"due:{item['id']}:2027-01-31:{stage}")
        old, latest = note(7), note(3)
        self.assertIsNone(json.loads(mobile.pending_notification(old['id'])))
        self.assertEqual(json.loads(mobile.pending_notification(latest['id']))['id'], latest['id'])
        self.call('PATCH', '/api/items/' + item['id'], {'due_date': '2027-02-28'})
        self.assertIsNone(json.loads(mobile.pending_notification(latest['id'])))

    def test_local_picker_and_camera_import_preserve_and_deduplicate_originals(self):
        source = Path(self.temporary.name) / 'picked.tmp'
        source.write_bytes(b'Receipt number ABC-144, total 15.00')
        first = json.loads(mobile.import_local_document('Receipt.txt', source))
        self.assertEqual(first['status'], 201)
        repeated = json.loads(mobile.import_local_document('Receipt.txt', source))
        self.assertEqual(repeated['status'], 200)
        self.assertEqual(first['body']['id'], repeated['body']['id'])
        self.assertEqual(len(self.repo.public_documents()), 1)
        result = json.loads(mobile.export_file('/api/documents/' + first['body']['id'] + '/download'))
        self.assertEqual(Path(result['path']).read_bytes(), source.read_bytes())
        self.assertEqual(json.loads(mobile.import_local_document('fake.jpg', source))['status'], 400)
        source.write_bytes(b'x' * (mobile.MAX_UPLOAD+1))
        self.assertEqual(json.loads(mobile.import_local_document('huge.txt', source))['status'], 400)

    def test_mobile_imports_without_web_dependencies(self):
        code = '''
import sys
class BlockWebImports:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'fastapi', 'starlette', 'pydantic', 'uvicorn'}:
            raise RuntimeError('Forbidden web dependency: ' + fullname)
sys.meta_path.insert(0, BlockWebImports())
from daykeep import mobile
from daykeep import domain
print('portable')
'''
        result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('portable', result.stdout)

    def test_native_session_and_capabilities(self):
        session = self.call('GET', '/api/session')['body']
        self.assertTrue(session['authenticated'])
        self.assertFalse(session['setup_required'])
        self.assertEqual(session['csrf_token'], 'native')
        state = self.call('GET', '/api/state')['body']
        self.assertTrue(state['capabilities']['native'])
        self.assertTrue(state['capabilities']['background'])
        self.assertEqual(state['capabilities']['version'], '1.5.0')
        self.assertFalse(self.repo.has_password())

    def test_crud_recurring_deadline_and_history(self):
        item = self.item(recurrence='monthly')
        url = '/api/items/' + item['id']
        self.assertEqual(self.call('POST', url + '/complete')['body']['due_date'], '2027-02-28')
        self.assertEqual(self.call('POST', url + '/complete')['body']['due_date'], '2027-03-31')
        changed = self.call('PATCH', url, {'amount_minor': 1099})
        self.assertEqual(changed['body']['amount_minor'], 1099)
        self.assertEqual(len(self.repo.list('history')), 3)
        self.assertEqual(self.call('DELETE', url)['status'], 200)
        self.assertEqual(self.call('PATCH', url, {'title': 'Gone'})['status'], 404)

    def test_document_review_download_link_and_delete(self):
        document = self.upload()
        duplicate = self.upload()
        self.assertEqual(duplicate['id'], document['id'])
        self.assertNotIn('storage_path', document)
        self.assertEqual(self.repo.list('items'), [])
        item = self.item(document_id=document['id'])
        self.assertEqual(self.call('DELETE', '/api/documents/' + document['id'])['status'], 409)
        exported = json.loads(mobile.export_file('/api/documents/' + document['id'] + '/download'))
        self.assertEqual(exported['filename'], 'bill.txt')
        self.assertIn(b'Broadband renewal', Path(exported['path']).read_bytes())
        self.assertEqual(Path(exported['path']).parent, self.repo.uploads_dir)
        self.call('DELETE', '/api/items/' + item['id'])
        self.assertEqual(self.call('DELETE', '/api/documents/' + document['id'])['status'], 200)
        self.assertFalse(Path(exported['path']).exists())

    def test_watch_validation_and_settings_secrets(self):
        self.assertEqual(self.call('POST', '/api/watches', {'title': 'Unsafe', 'url': 'http://127.0.0.1'})['status'], 422)
        result = self.call('POST', '/api/watches', {'title': 'Jobs', 'url': 'https://example.com/jobs', 'include_terms': 'remote'})
        self.assertEqual(result['status'], 201)
        identifier = result['body']['id']
        self.assertFalse(self.call('PATCH', '/api/watches/' + identifier, {'enabled': False})['body']['enabled'])
        self.assertEqual(self.call('DELETE', '/api/watches/' + identifier)['status'], 200)
        self.call('PATCH', '/api/settings', {'imap_password': 'secret', 'ntfy_token': 'token'})
        result = self.call('GET', '/api/state')
        self.assertNotIn('secret', json.dumps(result))
        self.assertTrue(result['body']['settings']['imap_password_configured'])

    def test_csv_recurring_candidates_do_not_auto_create(self):
        csv = 'date,description,amount\n2026-08-10,Music,-9.99\n2026-09-10,Music,-9.99\n2026-10-10,Music,-11.99\n'
        result = self.call('POST', '/api/import/transactions', {'csv_text': csv})
        self.assertEqual(result['status'], 200)
        self.assertEqual(result['body']['imported'], 3)
        self.assertEqual(result['body']['suggestions'][0]['price_change_minor'], 200)
        self.assertEqual(self.repo.list('items'), [])
        self.assertEqual(self.call('POST', '/api/import/transactions', {'csv_text': csv})['body']['duplicates'], 3)

    def test_background_bounds_and_native_delivery_independent_of_ntfy(self):
        notice = self.repo.notify('Due today', 'Phone bill', kind='reminder')
        self.repo.patch('notifications', notice['id'], {'delivered': True})
        read_notice = self.repo.notify('Read', 'Skip this')
        self.repo.patch('notifications', read_notice['id'], {'read': True})
        with patch('daykeep.automation.run_cycle') as run:
            values = json.loads(mobile.background_tick())
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs, {'max_watch_checks': 2, 'max_delivery_attempts': 1, 'budget_seconds': 35})
        self.assertEqual([x['id'] for x in values], [notice['id']])
        self.assertTrue(values[0]['delivered'])
        self.assertEqual(json.loads(mobile.pending_notification(notice['id']))['id'], notice['id'])
        self.assertTrue(json.loads(mobile.ack_notification(notice['id']))['ok'])
        current = self.repo.get('notifications', notice['id'])
        self.assertTrue(current['native_delivered'])
        self.assertTrue(current['delivered'])
        self.assertIsNone(json.loads(mobile.pending_notification(notice['id'])))
        with patch('daykeep.automation.run_cycle'):
            self.assertEqual(json.loads(mobile.background_tick()), [])

    def test_real_native_tick_creates_due_reminder_without_server(self):
        from zoneinfo import ZoneInfo
        today = datetime.now(timezone.utc).astimezone(ZoneInfo('Europe/London')).date().isoformat()
        item = self.item(due_date=today)
        notices = json.loads(mobile.background_tick())
        linked = [notice for notice in notices if notice.get('item_id') == item['id']]
        self.assertEqual(len(linked), 1)
        mobile.ack_notification(linked[0]['id'])
        self.assertEqual(json.loads(mobile.background_tick()), [])

    def test_user_read_is_rechecked_before_native_delivery(self):
        notice = self.repo.notify('Reminder', 'A task')
        self.assertIsNotNone(json.loads(mobile.pending_notification(notice['id'])))
        self.call('POST', '/api/notifications/' + notice['id'] + '/read')
        self.assertIsNone(json.loads(mobile.pending_notification(notice['id'])))

    def test_backup_restore_atomic_and_excludes_connections(self):
        document = self.upload()
        item = self.item(document_id=document['id'])
        self.call('PATCH', '/api/settings', {'imap_password': 'mail-secret', 'ntfy_token': 'push-secret'})
        export = json.loads(mobile.export_file('/api/backup'))
        self.assertNotIn('error', export)
        # Copy outside the live directory; native SAF import does the same.
        saved = Path(self.temporary.name) / 'saved.zip'
        saved.write_bytes(Path(export['path']).read_bytes())
        with zipfile.ZipFile(saved) as archive:
            db = archive.read('daykeep.sqlite3')
            self.assertNotIn(b'mail-secret', db)
            self.assertNotIn(b'push-secret', db)
        self.call('DELETE', '/api/items/' + item['id'])
        result = json.loads(mobile.restore_backup_file(str(saved)))
        self.assertEqual(result['status'], 200, result)
        self.assertTrue(result['body']['restored'])
        restored = Repository(self.directory)
        self.assertIsNotNone(restored.get('items', item['id']))
        self.assertEqual(restored.get_settings(include_secrets=True)['imap_password'], '')
        self.assertEqual(restored.get_settings(include_secrets=True)['ntfy_token'], '')
        self.assertFalse(restored.has_password())
        source = json.loads(mobile.export_file('/api/documents/' + document['id'] + '/download'))
        self.assertTrue(Path(source['path']).is_file())
        self.assertFalse(mobile._previous_directory(self.directory).exists())

    def test_bad_backup_keeps_existing_data(self):
        item = self.item()
        bad = Path(self.temporary.name) / 'bad.zip'
        with zipfile.ZipFile(bad, 'w') as archive:
            archive.writestr('manifest.json', '{}')
            archive.writestr('../escape', 'bad')
        result = json.loads(mobile.restore_backup_file(str(bad)))
        self.assertEqual(result['status'], 422)
        self.assertIsNotNone(self.repo.get('items', item['id']))
        self.assertFalse((Path(self.temporary.name) / 'escape').exists())

    def test_restore_rename_failure_rolls_back_existing_data(self):
        item = self.item()
        backup = json.loads(mobile.export_file('/api/backup'))
        saved = Path(self.temporary.name) / 'saved.zip'
        saved.write_bytes(Path(backup['path']).read_bytes())
        self.call('PATCH', '/api/items/' + item['id'], {'title': 'Keep this newer title'})
        actual_rename = os.rename
        def fail_new_directory(source, destination):
            if Path(source).name.startswith('.data.restore-new-') and Path(destination) == self.directory:
                raise OSError('simulated rename failure')
            return actual_rename(source, destination)
        with patch('daykeep.mobile.os.rename', side_effect=fail_new_directory):
            result = json.loads(mobile.restore_backup_file(str(saved)))
        self.assertEqual(result['status'], 422)
        self.assertEqual(self.call('GET', '/api/state')['body']['items'][0]['title'], 'Keep this newer title')
        self.assertFalse(mobile._previous_directory(self.directory).exists())

    def test_calendar_and_json_exports_are_private_files(self):
        item = self.item(title='Return, item; one', notes='First\nSecond')
        exported = json.loads(mobile.export_file('/api/calendar.ics'))
        calendar = Path(exported['path']).read_text()
        self.assertIn('SUMMARY:Return\\, item\\; one', calendar)
        self.assertIn(item['id'] + '@daykeep.local', calendar)
        exported = json.loads(mobile.export_file('/api/export'))
        data = json.loads(Path(exported['path']).read_text())
        self.assertEqual(data['items'][0]['id'], item['id'])
        self.assertEqual(set(data['settings']), {'timezone', 'reminder_days'})
        self.assertIn('error', json.loads(mobile.export_file('/etc/passwd')))

    def test_export_cleanup_never_deletes_originals(self):
        document = self.upload()
        original = json.loads(mobile.export_file('/api/documents/' + document['id'] + '/download'))
        self.assertFalse(json.loads(mobile.release_export(original['path']))['released'])
        self.assertTrue(Path(original['path']).is_file())
        exported = json.loads(mobile.export_file('/api/export'))
        self.assertTrue(json.loads(mobile.release_export(exported['path']))['released'])
        self.assertFalse(Path(exported['path']).exists())
        old = json.loads(mobile.export_file('/api/export'))
        os.utime(old['path'], (1, 1))
        mobile.initialize(str(self.directory))
        self.assertFalse(Path(old['path']).exists())
        self.assertTrue(Path(original['path']).is_file())

    def test_background_ingestion_defers_expensive_ocr(self):
        with patch('daykeep.extraction.extract_document') as extract:
            saved = mobile._ingest_document(self.repo, 'scan.pdf', b'%PDF-1.7\nscanned input', extract=False)
            extract.assert_not_called()
        self.assertTrue(saved['deferred_extraction'])
        self.assertEqual(saved['extraction_status'], 'manual')
        with patch('daykeep.extraction.extract_document', return_value={'text': 'Reviewed', 'mime': 'application/pdf', 'extraction_status': 'ready', 'extraction_note': '', 'suggestions': {'title': 'Scanned bill'}}):
            result = self.call('POST', '/api/documents/' + saved['id'] + '/extract')
        self.assertEqual(result['status'], 200)
        self.assertFalse(result['body']['deferred_extraction'])
        self.assertEqual(result['body']['text'], 'Reviewed')

    def test_background_network_does_not_block_ui_state(self):
        import threading
        started, release = threading.Event(), threading.Event()
        def checking(*args, **kwargs):
            started.set()
            release.wait(5)
        with patch('daykeep.automation.run_cycle', side_effect=checking):
            worker = threading.Thread(target=mobile.background_tick)
            worker.start()
            try:
                self.assertTrue(started.wait(2))
                self.assertEqual(self.call('GET', '/api/state')['status'], 200)
                self.assertEqual(self.call('POST', '/api/items', {'title': 'While checking'})['status'], 201)
            finally:
                release.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())

    def test_invalid_routes_and_payloads(self):
        self.assertEqual(json.loads(mobile.dispatch('GET', 'https://evil.example/api/state'))['status'], 404)
        self.assertEqual(json.loads(mobile.dispatch('POST', '/api/items', '[]'))['status'], 422)
        self.assertEqual(json.loads(mobile.dispatch('POST', '/api/items', '{broken'))['status'], 422)
        self.assertEqual(self.call('POST', '/api/items', {'title': 'Invalid', 'due_date': '2026-02-30'})['status'], 422)
        self.assertEqual(self.call('DELETE', '/api/unknown')['status'], 404)


if __name__ == '__main__':
    unittest.main()
