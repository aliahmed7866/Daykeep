import base64
from datetime import date
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient

from daykeep.app import create_app
from daykeep.db import Repository


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password_hash = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(self.temp.name, start_worker=False)
        self.client = TestClient(self.app, base_url="http://localhost")
        self.addCleanup(self.client.close)
        response = self.client.post('/api/setup', json={'password': 'daykeep-test-secret'})
        self.assertEqual(response.status_code, 200, response.text)
        self.headers = {'X-CSRF-Token': response.json()['csrf_token']}

    def post(self, path, data=None):
        return self.client.post(path, json=data or {}, headers=self.headers)

    def create_item(self, **extra):
        response = self.post('/api/items', {'title': 'Broadband renewal', 'kind': 'bill', 'due_date': '2027-01-31', **extra})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def upload(self, data=b'Example receipt\nTotal GBP 19.99\nReturn by 2027-02-20', filename='receipt.txt'):
        response = self.post('/api/documents', {'filename': filename, 'content_base64': base64.b64encode(data).decode()})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_authentication_and_csrf_required(self):
        guest = TestClient(self.app, base_url="http://localhost")
        self.addCleanup(guest.close)
        self.assertEqual(guest.get('/api/state').status_code, 401)
        self.assertEqual(guest.get('/api/export').status_code, 401)
        self.assertEqual(self.client.post('/api/items', json={'title': 'test'}).status_code, 403)
        self.assertEqual(self.client.post('/api/items', json={'title': 'test'}, headers={**self.headers, 'Origin': 'https://attacker.example'}).status_code, 403)
        self.assertEqual(self.client.get('/api/state').headers['cache-control'], 'no-store')

    def test_host_guard_blocks_dns_rebinding(self):
        response = self.client.get('/api/health', headers={'Host': 'attacker.example'})
        self.assertEqual(response.status_code, 400)
        response = self.client.post('/api/setup', json={'password': 'very-long-password'}, headers={'Host': 'attacker.example', 'Origin': 'http://attacker.example'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get('/api/health', headers={'Host': '[::1]:8096'}).status_code, 200)

    def test_malformed_auth_payload_is_validation_error(self):
        self.assertEqual(self.client.post('/api/login', json=[]).status_code, 422)
        self.assertEqual(self.client.post('/api/login', json={'password': {}}).status_code, 422)

    def test_login_logout_and_password_not_leaked(self):
        self.assertEqual(self.post('/api/logout').status_code, 200)
        self.assertFalse(self.client.get('/api/session').json()['authenticated'])
        self.assertEqual(self.client.post('/api/login', json={'password': 'incorrect-pass'}).status_code, 401)
        response = self.client.post('/api/login', json={'password': 'daykeep-test-secret'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('httponly', response.headers['set-cookie'].lower())
        self.assertIn('samesite=strict', response.headers['set-cookie'].lower())
        self.assertNotIn('daykeep-test-secret', self.client.get('/api/export').text)

    def test_login_rate_limit(self):
        for _ in range(10):
            response = self.client.post('/api/login', json={'password': 'bad-password'})
            self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.post('/api/login', json={'password': 'daykeep-test-secret'}).status_code, 429)

    def test_setup_not_replaced(self):
        response = self.client.post('/api/setup', json={'password': 'different-password'})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.post('/api/login', json={'password': 'daykeep-test-secret'}).status_code, 200)

    def test_remote_initial_setup_requires_explicit_option(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'DAYKEEP_ALLOW_REMOTE_SETUP': '0'}):
            remote = TestClient(create_app(directory, False), base_url='http://localhost', client=('198.51.100.22', 1000))
            self.addCleanup(remote.close)
            self.assertEqual(remote.post('/api/setup', json={'password': 'remote-secret'}).status_code, 403)

    def test_undo_one_off_payment_needs_csrf_and_is_atomic(self):
        item = self.create_item(amount_minor=900)
        path = '/api/items/' + item['id']
        completed = self.post(path + '/complete').json()
        payload = {'completion_id': completed['last_completion_id']}
        self.assertEqual(self.client.post(path + '/undo', json=payload).status_code, 403)
        self.assertEqual(self.post(path + '/undo', payload).json()['status'], 'active')
        self.assertEqual(self.post(path + '/undo', payload).status_code, 409)
        self.assertEqual(self.app.state.repo.list('history'), [])

    def test_monthly_recurrence_preserves_end_of_month_anchor(self):
        item = self.create_item(recurrence='monthly', amount_minor=2900)
        first = self.post(f"/api/items/{item['id']}/complete").json()
        self.assertEqual(first['due_date'], '2027-02-28')
        second = self.post(f"/api/items/{item['id']}/complete").json()
        self.assertEqual(second['due_date'], '2027-03-31')
        self.assertEqual(second['status'], 'active')
        self.assertEqual(len(self.app.state.repo.list('history')), 2)

    def test_yearly_leap_day_anchor(self):
        item = self.create_item(due_date='2024-02-29', recurrence='yearly')
        for _ in range(4):
            response = self.post(f"/api/items/{item['id']}/complete")
        self.assertEqual(response.json()['due_date'], '2028-02-29')

    def test_unconfirmed_cannot_complete_and_oneoff_cannot_double_complete(self):
        item = self.create_item(confirmed=False)
        self.assertEqual(self.post(f"/api/items/{item['id']}/complete").status_code, 409)
        self.client.patch(f"/api/items/{item['id']}", json={'confirmed': True}, headers=self.headers)
        self.assertEqual(self.post(f"/api/items/{item['id']}/complete").json()['status'], 'completed')
        self.assertEqual(self.post(f"/api/items/{item['id']}/complete").status_code, 409)

    def test_item_validation_rejects_invalid_dates_and_money(self):
        for field in [{'due_date': '2027-02-30'}, {'amount_minor': 10.5}, {'amount_minor': True}, {'amount_minor': -1}, {'currency': 'GB'}, {'recurrence': 'monthly', 'due_date': None}, {'confirmed': 'false'}, {'document_id': 'missing'}]:
            response = self.post('/api/items', {'title': 'Invalid', **field})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.app.state.repo.list('items'), [])

    def test_upload_deduplicates_and_preserves_original(self):
        document = self.upload()
        duplicate = self.upload(filename='another-name.txt')
        self.assertEqual(document['id'], duplicate['id'])
        self.assertNotIn('storage_path', document)
        self.assertNotIn('sha256', document)
        response = self.client.get(f"/api/documents/{document['id']}/download")
        self.assertEqual(response.content, b'Example receipt\nTotal GBP 19.99\nReturn by 2027-02-20')
        self.assertIn('attachment', response.headers['content-disposition'])
        self.assertIn('Example receipt', document['text'])

    def test_upload_type_magic_and_filename_safety(self):
        response = self.post('/api/documents', {'filename': 'evil.pdf', 'content_base64': base64.b64encode(b'not a pdf').decode()})
        self.assertEqual(response.status_code, 422)
        response = self.post('/api/documents', {'filename': 'bad.html', 'content_base64': base64.b64encode(b'<script>bad</script>').decode()})
        self.assertEqual(response.status_code, 422)
        response = self.post('/api/documents', {'filename': 'good.txt', 'content_base64': 'not base64!!!'})
        self.assertEqual(response.status_code, 422)
        doc = self.upload(filename='../../receipt.txt')
        self.assertEqual(doc['filename'], 'receipt.txt')
        original = self.app.state.repo.get('documents', doc['id'])
        self.assertEqual(Path(original['storage_path']).name, original['storage_path'])

    def test_linked_document_cannot_be_deleted(self):
        document = self.upload()
        item = self.create_item(document_id=document['id'])
        self.assertEqual(self.client.delete(f"/api/documents/{document['id']}", headers=self.headers).status_code, 409)
        self.assertEqual(self.client.delete(f"/api/items/{item['id']}", headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get(f"/api/documents/{document['id']}/download").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/documents/{document['id']}", headers=self.headers).status_code, 200)

    def test_settings_hide_secrets_and_validate(self):
        response = self.client.patch('/api/settings', json={'ntfy_token': 'private-ntfy-token', 'imap_password': 'mail-secret', 'timezone': 'Europe/London'}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('ntfy_token', response.json())
        self.assertTrue(response.json()['ntfy_token_configured'])
        self.assertNotIn('mail-secret', self.client.get('/api/state').text)
        for values in [{'timezone': 'Not/AZone'}, {'reminder_days': [-1]}, {'imap_port': 143}, {'ntfy_url': 'https://localhost/test'}, {'imap_enabled': True}]:
            self.assertEqual(self.client.patch('/api/settings', json=values, headers=self.headers).status_code, 422)

    def test_backup_omits_auth_secrets_and_contains_files(self):
        document = self.upload()
        item = self.create_item(document_id=document['id'])
        self.client.patch('/api/settings', json={'ntfy_token': 'private-ntfy-token', 'imap_password': 'mail-secret', 'ntfy_url': 'https://ntfy.sh/private-topic-secret'}, headers=self.headers)
        response = self.client.get('/api/backup')
        self.assertEqual(response.status_code, 200, response.text if response.status_code != 200 else '')
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(json.loads(archive.read('manifest.json'))['authentication_included'], False)
            data = archive.read('daykeep.sqlite3')
            self.assertNotIn(b'private-ntfy-token', data)
            self.assertNotIn(b'mail-secret', data)
            self.assertNotIn(b'private-topic-secret', data)
            self.assertNotIn(b'pbkdf2-sha256', data)
            self.assertEqual(len([name for name in archive.namelist() if name.startswith('uploads/')]), 1)
            db = Path(self.temp.name) / 'backup-read.sqlite3'
            db.write_bytes(data)
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute('SELECT count(*) FROM auth').fetchone()[0], 0)
                self.assertEqual(con.execute('SELECT count(*) FROM sessions').fetchone()[0], 0)
                self.assertEqual(con.execute("SELECT count(*) FROM records WHERE collection='items'").fetchone()[0], 1)

    def test_calendar_escaping_and_unconfirmed_exclusion(self):
        item = self.create_item(title='Bill, renewal; £100', notes='Line one\nLine two\\path')
        hidden = self.create_item(title='Unconfirmed', confirmed=False)
        result = self.client.get('/api/calendar.ics')
        self.assertEqual(result.status_code, 200)
        self.assertIn('SUMMARY:Bill\\, renewal\\; £100', result.text)
        self.assertIn('DESCRIPTION:Line one\\nLine two\\\\path', result.text)
        self.assertIn('DTEND;VALUE=DATE:20270201', result.text)
        self.assertNotIn('Unconfirmed', result.text)
        self.assertIn(item['id'] + '@daykeep.local', result.text)

    def test_csv_import_requires_review_and_is_repeatable(self):
        data = 'date,description,amount,currency\n2026-08-10,Music,-9.99,GBP\n2026-09-10,Music,-9.99,GBP\n2026-10-10,Music,-11.99,GBP\n'
        response = self.post('/api/import/transactions', {'csv_text': data})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['imported'], 3)
        self.assertEqual(response.json()['suggestions'][0]['price_change_minor'], 200)
        self.assertEqual(self.app.state.repo.list('items'), [])
        repeated = self.post('/api/import/transactions', {'csv_text': data}).json()
        self.assertEqual(repeated['imported'], 0)
        self.assertEqual(repeated['duplicates'], 3)

    def test_invalid_csv_does_not_partially_import(self):
        data = 'date,description,amount\n2026-08-10,Music,-9.99\nBAD,Music,-9.99\n'
        self.assertEqual(self.post('/api/import/transactions', {'csv_text': data}).status_code, 422)
        self.assertEqual(self.app.state.repo.list('transactions'), [])

    def test_watch_validation_and_reconfiguration(self):
        for url in ('file:///etc/passwd', 'http://127.0.0.1/', 'https://10.1.2.3/', 'https://localhost/', 'https://example.com:8080/', 'https://user:password@example.com/'):
            self.assertEqual(self.post('/api/watches', {'title': 'unsafe', 'url': url}).status_code, 422)
        response = self.post('/api/watches', {'title': 'Jobs', 'url': 'https://example.com/jobs', 'include_terms': 'remote', 'interval_minutes': 15})
        self.assertEqual(response.status_code, 201, response.text)
        watch = response.json()
        watch.update(content_hash='old', last_match=True, next_check='2099-01-01T00:00:00+00:00')
        self.app.state.repo.save('watches', watch)
        changed = self.client.patch('/api/watches/' + watch['id'], json={'include_terms': 'python'}, headers=self.headers).json()
        self.assertIsNone(changed['next_check'])
        self.assertNotIn('content_hash', changed)
        self.assertNotIn('last_match', changed)

    def test_atomic_notification_patch_preserves_concurrent_fields(self):
        repo = self.app.state.repo
        notice = repo.notify('Due', 'Reminder')
        repo.patch('notifications', notice['id'], {'delivered': True, 'delivery_attempts': 1})
        response = self.post('/api/notifications/' + notice['id'] + '/read')
        self.assertTrue(response.json()['delivered'])
        self.assertTrue(response.json()['read'])
        repo.patch('notifications', notice['id'], {'delivered': False})
        response = self.post('/api/notifications/read-all')
        current = repo.get('notifications', notice['id'])
        self.assertFalse(current['delivered'])
        self.assertTrue(current['read'])
        self.assertEqual(current['delivery_attempts'], 1)

    def test_notification_dedup_persists_and_marks_read(self):
        repo = self.app.state.repo
        notice = repo.notify('Due', 'Original document available', dedupe_key='stable')
        another = Repository(self.temp.name)
        self.assertIsNone(another.notify('Due', 'same', dedupe_key='stable'))
        response = self.post('/api/notifications/' + notice['id'] + '/read')
        self.assertTrue(response.json()['read'])
        self.assertEqual(self.post('/api/notifications/read-all').json()['updated'], 1)


if __name__ == '__main__':
    unittest.main()
