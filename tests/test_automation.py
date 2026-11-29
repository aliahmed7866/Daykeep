import copy
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

from daykeep import automation
from daykeep.network import FetchError, Response, public_target, safe_request
from daykeep.mail import sync_email


class MemoryRepo:
    def __init__(self):
        self.rows = {}
        self.settings = {"timezone": "Europe/London", "reminder_days": [7, 3, 1, 0]}
        self.keys = set()
    def list(self, kind):
        return copy.deepcopy(list(self.rows.get(kind, {}).values()))
    def get(self, kind, key):
        return copy.deepcopy(self.rows.get(kind, {}).get(key))
    def save(self, kind, record):
        self.rows.setdefault(kind, {})[record['id']] = copy.deepcopy(record)
        return record
    def patch(self, kind, record_id, changes):
        value = self.get(kind, record_id)
        if value is None:
            return None
        value.update(changes)
        return self.save(kind, value)
    def get_settings(self, include_secrets=False):
        return copy.deepcopy(self.settings)
    def notify(self, title, body, **kwargs):
        key = kwargs.pop('dedupe_key', None)
        if key and key in self.keys:
            return None
        self.keys.add(key)
        value = {'id': str(len(self.keys)), 'title': title, 'body': body, 'created_at': automation.stamp(), 'delivered': False, **kwargs}
        return self.save('notifications', value)


class NetworkTests(unittest.TestCase):
    def test_rejects_private_mixed_dns_and_credentials(self):
        private = [(2, 1, 6, '', ('10.0.0.1', 80))]
        mixed = private + [(2, 1, 6, '', ('93.184.216.34', 80))]
        for address in [private, mixed]:
            with patch('daykeep.network.socket.getaddrinfo', return_value=address):
                with self.assertRaises(FetchError):
                    public_target('https://example.com')
        for url in ['file:///etc/passwd', 'https://user:secret@example.com', 'http://localhost', 'http://example.com:22', 'http://[::1]/']:
            with self.assertRaises(FetchError):
                public_target(url)

    def test_connection_is_pinned_to_verified_ip(self):
        response = MagicMock()
        response.status = 200
        response.getheaders.return_value = [('Content-Type', 'text/plain')]
        response.read1.side_effect = [b'hello', b'']
        connection = MagicMock()
        connection.getresponse.return_value = response
        dns = [(2, 1, 6, '', ('93.184.216.34', 443))]
        with patch('daykeep.network.socket.getaddrinfo', return_value=dns), patch('daykeep.network.http.client.HTTPSConnection', return_value=connection) as ctor, patch('daykeep.network.socket.create_connection') as dial:
            result = safe_request('https://example.com/path')
            self.assertEqual(result.body, b'hello')
            self.assertEqual(ctor.call_args.args[0], 'example.com')
            connection._create_connection(('example.com', 443))
            self.assertEqual(dial.call_args.args[0], ('93.184.216.34', 443))

    def test_redirect_to_private_is_blocked(self):
        response = MagicMock()
        response.status = 302
        response.getheaders.return_value = [('location', 'http://127.0.0.1/private')]
        connection = MagicMock()
        connection.getresponse.return_value = response
        with patch('daykeep.network.socket.getaddrinfo', side_effect=[[(2, 1, 6, '', ('93.184.216.34', 80))], [(2, 1, 6, '', ('127.0.0.1', 80))]]), patch('daykeep.network.http.client.HTTPConnection', return_value=connection):
            with self.assertRaises(FetchError):
                safe_request('http://example.com')
            self.assertEqual(connection.request.call_count, 1)

    def test_authorization_not_forwarded_on_post_redirect(self):
        response = MagicMock()
        response.status = 307
        response.getheaders.return_value = [('location', 'https://other.example/topic')]
        connection = MagicMock()
        connection.getresponse.return_value = response
        with patch('daykeep.network.socket.getaddrinfo', return_value=[(2, 1, 6, '', ('93.184.216.34', 443))]), patch('daykeep.network.http.client.HTTPSConnection', return_value=connection):
            with self.assertRaises(FetchError):
                safe_request('https://example.com/topic', method='POST', headers={'Authorization': 'Bearer test'})
            self.assertEqual(connection.request.call_count, 1)


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.repo = MemoryRepo()
        self.watch = {'id': 'w1', 'title': 'Laptop', 'url': 'https://example.com', 'include_terms': 'laptop, in stock', 'exclude_terms': 'sold out', 'price_below': 500, 'currency': 'GBP', 'enabled': True, 'interval_minutes': 15}
        self.repo.save('watches', self.watch)
    def response(self, text):
        return Response('https://example.com', 200, {'content-type': 'text/html'}, text.encode())
    def test_first_matching_page_alerts_unchanged_does_not(self):
        with patch('daykeep.automation.safe_request', return_value=self.response('<h1>Laptop</h1><p>In stock £499</p>')):
            automation.check_watch(self.repo, self.watch)
            result = automation.check_watch(self.repo, self.watch)
        self.assertEqual(len(self.repo.list('notifications')), 1)
        self.assertEqual(result['last_price'], 499)
        self.assertEqual(result['last_status'], 'Match found')
    def test_ambiguous_prices_and_exclusion_do_not_alert(self):
        for html in ['Laptop in stock £499 £699', 'Laptop in stock sold out £499', '<script>Laptop in stock £1</script><p>Other products today</p>']:
            with patch('daykeep.automation.safe_request', return_value=self.response(html)):
                automation.check_watch(self.repo, self.watch)
        self.assertFalse(self.repo.list('notifications'))
    def test_price_watch_ignores_footer_changes_but_reports_lower_price(self):
        for price, footer in [(499,'Monday'),(499,'Tuesday'),(489,'Wednesday')]:
            html = f'<h1>Laptop</h1><p>In stock £{price}</p><p>{footer}</p>'
            with patch('daykeep.automation.safe_request',return_value=self.response(html)):
                automation.check_watch(self.repo,self.watch)
        self.assertEqual(len(self.repo.list('notifications')), 2)

    def test_matching_page_can_disappear_and_reappear(self):
        for html in ['Laptop in stock £499', 'Laptop sold out £499', 'Laptop in stock £499']:
            with patch('daykeep.automation.safe_request', return_value=self.response(html)):
                automation.check_watch(self.repo, self.watch)
        self.assertEqual(len(self.repo.list('notifications')), 2)
        self.assertEqual(self.repo.get('watches', 'w1')['change_sequence'], 3)

    def test_deleted_watch_is_not_resurrected(self):
        def delete_while_fetching(*args, **kwargs):
            self.repo.rows['watches'].pop('w1')
            return self.response('Laptop in stock £499')
        with patch('daykeep.automation.safe_request', side_effect=delete_while_fetching):
            automation.check_watch(self.repo, self.watch)
        self.assertIsNone(self.repo.get('watches', 'w1'))
        self.assertFalse(self.repo.list('notifications'))

    def test_worker_check_budget_is_bounded(self):
        for index in range(10):
            self.repo.save('watches', {**self.watch, 'id': str(index)})
        with patch('daykeep.automation.check_watch') as check:
            automation.run_cycle(self.repo, max_watch_checks=6, max_delivery_attempts=6)
        self.assertEqual(check.call_count, 6)

    def test_worker_time_budget_stops_and_reduces_http_timeout(self):
        for index in range(5):
            self.repo.save('watches', {**self.watch, 'id': str(index)})
        clock = {'now': 0.0}
        def consume_time(*args, **kwargs):
            clock['now'] += 10
        with patch('daykeep.automation.time.monotonic', side_effect=lambda: clock['now']), patch('daykeep.automation.check_watch', side_effect=consume_time) as check:
            automation.run_cycle(self.repo, max_watch_checks=10, budget_seconds=15)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(check.call_args_list[0].kwargs['timeout'], 7.5)
        self.assertEqual(check.call_args_list[1].kwargs['timeout'], 2.5)

    def test_zero_worker_budget_still_creates_offline_reminders(self):
        self.repo.save('items', {'id': 'due', 'title': 'Due item', 'status': 'active', 'confirmed': True, 'due_date': '2000-01-01'})
        with patch('daykeep.automation.safe_request') as fetch:
            automation.run_cycle(self.repo, budget_seconds=0)
        fetch.assert_not_called()
        self.assertEqual(len(self.repo.list('notifications')), 1)

    def test_failure_preserves_last_good_excerpt_and_backs_off(self):
        with patch('daykeep.automation.safe_request', return_value=self.response('Laptop in stock £499')):
            first = automation.check_watch(self.repo, self.watch)
        with patch('daykeep.automation.safe_request', side_effect=FetchError('Blocked')):
            automation.check_watch(self.repo, self.watch)
            failed = automation.check_watch(self.repo, self.watch)
        self.assertEqual(failed['last_excerpt'], first['last_excerpt'])
        self.assertEqual(failed['failure_count'], 2)
        next_check = automation.parse_stamp(failed['next_check'])
        checked = automation.parse_stamp(failed['last_checked'])
        self.assertEqual(next_check - checked, timedelta(minutes=30))


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.repo = MemoryRepo()
        self.now = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
        self.item = {'id': 'i1', 'title': 'Internet bill', 'status': 'active', 'confirmed': True, 'due_date': '2026-12-01', 'amount_minor': 2599, 'currency': 'GBP', 'document_id': 'doc1'}
    def test_catchup_dedupe_and_confirmation(self):
        self.repo.save('items', self.item)
        automation.due_reminders(self.repo, self.now)
        automation.due_reminders(self.repo, self.now)
        notes = self.repo.list('notifications')
        self.assertEqual(len(notes), 1)
        self.assertIn('GBP 25.99', notes[0]['body'])
        self.assertEqual(notes[0]['document_id'], 'doc1')
        self.repo.save('items', {**self.item, 'id': 'draft', 'confirmed': False})
        automation.due_reminders(self.repo, self.now)
        self.assertEqual(len(self.repo.list('notifications')), 1)
        automation.due_reminders(self.repo, self.now + timedelta(days=4))
        automation.due_reminders(self.repo, self.now + timedelta(days=5))
        self.assertEqual(len(self.repo.list('notifications')), 2)
    def test_long_range_reminder_offset_is_honoured(self):
        self.repo.settings['reminder_days'] = [180, 7, 0]
        self.repo.save('items', {**self.item, 'due_date': (self.now.date() + timedelta(days=180)).isoformat()})
        automation.due_reminders(self.repo, self.now)
        notifications = self.repo.list('notifications')
        self.assertEqual(len(notifications), 1)
        self.assertIn('Due in 180 days', notifications[0]['body'])

    def test_delivery_does_not_reset_concurrent_read_flag(self):
        self.repo.settings['ntfy_url'] = 'https://ntfy.sh/test-topic'
        for should_fail in (False, True):
            note = self.repo.notify('Notice', 'Something', dedupe_key=str(should_fail))
            def send(*args, **kwargs):
                self.repo.patch('notifications', note['id'], {'read': True})
                if should_fail:
                    raise FetchError('offline')
            with patch('daykeep.automation.safe_request', side_effect=send):
                automation.deliver_notifications(self.repo, self.now)
            self.assertTrue(self.repo.get('notifications', note['id'])['read'])
            self.assertEqual(self.repo.get('notifications', note['id'])['delivered'], not should_fail)

    def test_failed_push_retries_durably(self):
        self.repo.settings['ntfy_url'] = 'https://ntfy.sh/test-topic'
        self.repo.notify('Due today', 'Something', dedupe_key='n1')
        with patch('daykeep.automation.safe_request', side_effect=FetchError('offline')):
            automation.deliver_notifications(self.repo, self.now)
        notification = self.repo.list('notifications')[0]
        self.assertFalse(notification['delivered'])
        self.assertEqual(notification['delivery_attempts'], 1)
        with patch('daykeep.automation.safe_request') as send:
            automation.deliver_notifications(self.repo, self.now + timedelta(minutes=1))
            send.assert_not_called()
            automation.deliver_notifications(self.repo, self.now + timedelta(minutes=3))
        self.assertTrue(self.repo.list('notifications')[0]['delivered'])
    def test_phone_delivery_is_bounded_and_skips_read_notices(self):
        self.repo.settings['ntfy_url'] = 'https://ntfy.sh/test-topic'
        for i in range(25):
            self.repo.notify('Notice', 'Something', dedupe_key=str(i))
        self.repo.rows['notifications']['1']['read'] = True
        with patch('daykeep.automation.safe_request') as send:
            automation.deliver_notifications(self.repo, self.now)
            self.assertEqual(send.call_count, 20)
        self.assertFalse(self.repo.rows['notifications']['1']['delivered'])



class MailTests(unittest.TestCase):
    def test_mail_is_readonly_and_deduplicated(self):
        repo = MemoryRepo()
        repo.settings.update(imap_host='imap.example.com', imap_user='person', imap_password='secret')
        client = MagicMock()
        client.select.return_value = ('OK', [])
        client.response.return_value = ('UIDVALIDITY', [b'12345'])
        raw = b'Subject: Council bill\r\nContent-Type: text/plain\r\n\r\nDue by 2026-12-10\r\n'
        def uid(command, *args):
            if command == 'search':
                return 'OK', [b'1']
            if args[-1] == '(RFC822.SIZE)':
                return 'OK', [b'1 (RFC822.SIZE 100)']
            return 'OK', [(b'1 (BODY[] {100}', raw), b')']
        client.uid.side_effect = uid
        ingested = []
        def ingest(name, data):
            ingested.append((name, data))
            return {'id': 'doc1'}
        with patch('daykeep.mail.PublicIMAP', return_value=client):
            first = sync_email(repo, ingest)
            second = sync_email(repo, ingest)
        self.assertEqual(first['imported'], 1)
        self.assertEqual(second['skipped'], 1)
        self.assertEqual(len(ingested), 1)
        self.assertTrue(client.select.call_args.kwargs['readonly'])
        self.assertTrue(any(c.args[-1] == '(BODY.PEEK[])' for c in client.uid.call_args_list))
    def test_mail_backlog_advances_beyond_newest_fifty(self):
        repo = MemoryRepo()
        repo.settings.update(imap_host='imap.example.com', imap_user='person', imap_password='secret')
        client = MagicMock()
        client.select.return_value = ('OK', [])
        client.response.return_value = ('UIDVALIDITY', [b'12345'])
        def uid(command, *args):
            if command == 'search':
                return 'OK', [' '.join(map(str, range(1, 61))).encode()]
            if args[-1] == '(RFC822.SIZE)':
                return 'OK', [b'1 (RFC822.SIZE 100)']
            raw = b'Subject: Bill ' + args[0] + b'\r\nContent-Type: text/plain\r\n\r\nA bill\r\n'
            return 'OK', [(b'1 (BODY[] {100}', raw), b')']
        client.uid.side_effect = uid
        with patch('daykeep.mail.PublicIMAP', return_value=client):
            first = sync_email(repo, lambda name, data: {'id': name})
            second = sync_email(repo, lambda name, data: {'id': name})
            third = sync_email(repo, lambda name, data: {'id': name})
        self.assertEqual(first['imported'], 50)
        self.assertEqual(second['imported'], 10)
        self.assertEqual(third['imported'], 0)
        self.assertEqual(third['skipped'], 60)
        self.assertEqual(len(repo.list('mail_imports')), 60)

    def test_mobile_attachment_batches_resume_without_losing_files(self):
        from email.message import EmailMessage
        repo = MemoryRepo()
        repo.settings.update(imap_host='imap.example.com', imap_user='person', imap_password='secret')
        message = EmailMessage()
        message['Subject'] = 'Receipts'
        message.set_content('Please see all five receipts.')
        for index in range(5):
            message.add_attachment(f'Receipt {index}'.encode(), maintype='text', subtype='plain', filename=f'receipt-{index}.txt')
        raw = message.as_bytes()
        client = MagicMock()
        client.select.return_value = ('OK', [])
        client.response.return_value = ('UIDVALIDITY', [b'12345'])
        def uid(command, *args):
            if command == 'search':
                return 'OK', [b'1']
            if args[-1] == '(RFC822.SIZE)':
                return 'OK', [f'1 (RFC822.SIZE {len(raw)})'.encode()]
            return 'OK', [(b'1 (BODY[] {})', raw), b')']
        client.uid.side_effect = uid
        imported = []
        def ingest(name, data):
            existing = repo.get('documents', name)
            if existing:
                return existing
            imported.append(name)
            return repo.save('documents', {'id': name, 'filename': name, 'extraction_note': 'Original saved without background OCR.'})
        with patch('daykeep.mail.PublicIMAP', return_value=client):
            first = sync_email(repo, ingest, max_messages=2, max_attachments=2, budget_seconds=20)
            state = repo.list('mail_imports')[0]
            self.assertFalse(state['complete'])
            self.assertEqual(state['pending_attachments'], 3)
            self.assertIn('3 supported attachment', repo.get('documents', 'Receipts.eml')['extraction_note'])
            second = sync_email(repo, ingest, max_messages=2, max_attachments=2, budget_seconds=20)
            third = sync_email(repo, ingest, max_messages=2, max_attachments=2, budget_seconds=20)
        self.assertEqual([first['attachments_imported'], second['attachments_imported'], third['attachments_imported']], [2, 2, 1])
        self.assertTrue(repo.list('mail_imports')[0]['complete'])
        self.assertEqual(len(imported), 6)
        self.assertEqual(repo.get('documents', 'Receipts.eml')['email_attachments_pending'], 0)

    def test_zero_mail_budget_does_not_open_network_connection(self):
        with patch('daykeep.mail.PublicIMAP') as connect:
            result = sync_email(MemoryRepo(), lambda name, data: {}, budget_seconds=0)
        connect.assert_not_called()
        self.assertEqual(result['imported'], 0)
        self.assertIn('time limit', result['errors'][0])



if __name__ == '__main__':
    unittest.main()
