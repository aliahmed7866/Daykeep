from datetime import date
import tempfile
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from daykeep.extraction import extract_document, suggest_fields, _scanned_pdf_text
from daykeep.finance import advance_due_date, import_transactions, payment_schedule


class ReceiptReviewTests(unittest.TestCase):
    def test_decimal_comma_and_grouped_totals(self):
        for text, currency, amount in [
            ('Total €12,99', 'EUR', 1299), ('Grand total EUR 1.234,56', 'EUR', 123456),
            ('Amount due GBP 1,234.56', 'GBP', 123456), ('Balance due CAD 12.90', 'CAD', 1290),
            ('Total: £0.00', 'GBP', 0), ('Total AED 80', 'AED', 8000),
        ]:
            with self.subTest(text=text):
                result = suggest_fields(text, 'receipt.txt')
                self.assertEqual((result['currency'], result['amount_minor']), (currency, amount))

    def test_ambiguous_and_malformed_amounts_are_not_pre_filled(self):
        for text in ('Total €1.234', 'Total £1,234', 'Total GBP 19.9999',
                     'Total €1 234,50', 'Total GBP 4,5,6', 'Total £10.99 and Total £11.99'):
            with self.subTest(text=text):
                self.assertIsNone(suggest_fields(text, 'receipt.txt')['amount_minor'])

    def test_warranty_date_and_ambiguous_deadlines(self):
        receipt = 'Purchased: 2025-03-04\nWarranty ends: 4 March 2027'
        self.assertEqual(suggest_fields(receipt, 'w.txt')['due_date'], '2027-03-04')
        self.assertIsNone(suggest_fields(receipt+'\nDue 2026-12-28', 'w.txt')['due_date'])


class PaymentScheduleTests(unittest.TestCase):
    def test_counts_every_repeat_and_handles_month_end(self):
        common = {'kind':'bill','status':'active','confirmed':True}
        items = [
            dict(common,id='weekly',recurrence='weekly',due_date='2020-01-06'),
            dict(common,id='monthly',recurrence='monthly',due_date='2026-01-31',anchor_day=31),
            dict(common,id='once',recurrence='none',due_date='2026-02-28'),
            dict(common,id='past',recurrence='none',due_date='2024-02-01'),
            dict(common,id='unconfirmed',confirmed=False,recurrence='none',due_date='2026-02-28'),
        ]
        result = payment_schedule(items, date(2026, 2, 28))
        self.assertEqual([entry['date'] for entry in result if entry['item_id']=='weekly'],
                         ['2026-03-02','2026-03-09','2026-03-16','2026-03-23'])
        self.assertEqual([entry['item_id'] for entry in result[:2]], ['monthly','once'])
        self.assertEqual(len(result), 6)

class Repo:
    def __init__(self):
        self.records = {}
    def list(self, kind):
        return list(self.records.get(kind, {}).values())
    def save(self, kind, record):
        self.records.setdefault(kind, {})[record['id']] = record
    def save_many(self, kind, records):
        for record in records:
            self.save(kind, record)


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {'DAYKEEP_ANDROID': '0'})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_android_image_uses_bundled_native_ocr_without_subprocess(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'photo.jpg'
            path.write_bytes(b'image fixture')
            with patch.dict(os.environ, {'DAYKEEP_ANDROID': '1'}), patch('daykeep.extraction._native_ocr_text', return_value='Invoice\nPayment due: 2026-12-15\nAmount due: £12.99') as native, patch('daykeep.extraction.subprocess.run') as command:
                result = extract_document(path, 'photo.jpg')
            native.assert_called_once_with(path)
            command.assert_not_called()
            self.assertEqual(result['suggestions']['due_date'], '2026-12-15')
            self.assertEqual(result['suggestions']['amount_minor'], 1299)
            self.assertEqual(result['extraction_status'], 'ready')

    def test_android_scanned_pdf_uses_native_fallback_with_limit_note(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scan.pdf'
            path.write_bytes(b'%PDF-1.4 fixture')
            with patch.dict(os.environ, {'DAYKEEP_ANDROID': '1'}), patch('daykeep.extraction._pdf_text_android', return_value=''), patch('daykeep.extraction._native_ocr_text', return_value='Payment due: 2026-12-15'), patch('daykeep.extraction.subprocess.run') as command:
                result = extract_document(path, 'scan.pdf')
            command.assert_not_called()
            self.assertEqual(result['suggestions']['due_date'], '2026-12-15')
            self.assertIn('first 3 scanned pages', result['extraction_note'])

    def test_android_native_ocr_failure_keeps_original_for_review(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scan.jpg'
            path.write_bytes(b'image fixture')
            with patch.dict(os.environ, {'DAYKEEP_ANDROID': '1'}), patch('daykeep.extraction._native_ocr_text', side_effect=ValueError('OCR failed')), patch('daykeep.extraction.subprocess.run') as command:
                result = extract_document(path, 'scan.jpg')
            command.assert_not_called()
            self.assertEqual(result['extraction_status'], 'manual')
            self.assertTrue(path.exists())

    def test_android_pdf_text_limits_page_count(self):
        from daykeep.extraction import _pdf_text_android
        page = Mock()
        page.get_contents.return_value = None
        page.extract_text.return_value = 'Some text'
        reader = Mock()
        reader.pages = [page] * 100
        with patch('pypdf.PdfReader', return_value=reader):
            result = _pdf_text_android('test.pdf')
        self.assertEqual(page.extract_text.call_count, 50)
        self.assertLessEqual(len(result), 200000)

    def test_bill_suggestions_require_explicit_deadline(self):
        result = suggest_fields('Invoice\nDate: 2026-11-02\nPayment due: 15 December 2026\nAmount due: £12.99', 'bill.txt')
        self.assertEqual(result['due_date'], '2026-12-15')
        self.assertEqual(result['amount_minor'], 1299)
        self.assertEqual(result['kind'], 'bill')
        self.assertIsNone(suggest_fields('Invoice date: 2026-12-10', 'invoice.txt')['due_date'])
        self.assertIsNone(suggest_fields('Payment due upon receipt. Invoice date 2026-12-10', 'invoice.txt')['due_date'])

    def test_ambiguous_deadlines_not_selected(self):
        result = suggest_fields('Payment due 2026-12-10\nReturn by 2026-12-20', 'receipt.txt')
        self.assertIsNone(result['due_date'])

    def test_text_file_and_html_email(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'doc.txt'
            p.write_text('Retailer: Shop\nReturn by 20/12/2026\nTotal: GBP 39.99')
            result = extract_document(p, 'receipt.txt')
            self.assertEqual(result['extraction_status'], 'ready')
            self.assertEqual(result['suggestions']['due_date'], '2026-12-20')
            self.assertEqual(result['suggestions']['merchant'], 'Shop')
            p.write_bytes(b'Subject: Renewal notice\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>Renews on 2026-12-30</p><script>bad</script>')
            result = extract_document(p, 'notice.eml')
            self.assertNotIn('bad', result['text'])
            self.assertEqual(result['suggestions']['due_date'], '2026-12-30')
            self.assertEqual(result['suggestions']['title'], 'Renewal notice')

    def test_missing_ocr_keeps_original_manual(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'image.png'
            p.write_bytes(b'not actually an image')
            with patch('daykeep.extraction.shutil.which', return_value=None):
                result = extract_document(p, 'receipt.png')
            self.assertEqual(result['extraction_status'], 'unavailable')
            self.assertIsNone(result['suggestions']['due_date'])

    def test_scanned_pdf_ocr_fallback_and_page_limit_note(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'scan.pdf'
            p.write_bytes(b'%PDF-1.4\n')
            note = 'Only up to the first 3 scanned pages are processed. Verify the complete original.'
            with patch('daykeep.extraction._pdf_text', return_value=''), patch(
                    'daykeep.extraction._scanned_pdf_text', return_value=('Payment due: 15 December 2026\nTotal: GBP 12.99', note)) as ocr:
                result = extract_document(p, 'scan.pdf')
            ocr.assert_called_once_with(p)
            self.assertEqual(result['extraction_status'], 'ready')
            self.assertEqual(result['suggestions']['due_date'], '2026-12-15')
            self.assertEqual(result['suggestions']['amount_minor'], 1299)
            self.assertIn('first 3', result['extraction_note'])

    def test_text_pdf_does_not_trigger_ocr(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'text.pdf'
            p.write_bytes(b'%PDF-1.4\n')
            with patch('daykeep.extraction._pdf_text', return_value='Invoice text'), patch(
                    'daykeep.extraction._scanned_pdf_text') as ocr:
                result = extract_document(p, 'text.pdf')
            ocr.assert_not_called()
            self.assertEqual(result['extraction_status'], 'ready')

    def test_scanned_pdf_missing_tools_keeps_manual_original(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / 'scan.pdf'
            p.write_bytes(b'%PDF-1.4\n')
            with patch('daykeep.extraction._pdf_text', return_value=''), patch(
                    'daykeep.extraction.shutil.which', return_value=None):
                result = extract_document(p, 'scan.pdf')
            self.assertEqual(result['extraction_status'], 'manual')
            self.assertIn('Poppler', result['extraction_note'])
            self.assertTrue(p.exists())

    def test_scanned_pdf_renderer_and_ocr_are_bounded(self):
        def render(command, **kwargs):
            self.assertEqual(command[1:8], ['-f', '1', '-l', '3', '-scale-to', '1800', '-png'])
            self.assertLessEqual(kwargs['timeout'], 15)
            for number in range(1, 5):
                Path(f'{command[-1]}-{number}.png').write_bytes(b'image')
            return Mock(returncode=0)
        with patch('daykeep.extraction.shutil.which', side_effect=lambda name: '/bin/' + name), patch(
                'daykeep.extraction.subprocess.run', side_effect=render), patch(
                'daykeep.extraction._run_text', return_value='Recognised text') as ocr:
            text, note = _scanned_pdf_text(Path('/tmp/scan.pdf'))
        self.assertEqual(ocr.call_count, 3)
        self.assertTrue(all(call.kwargs['timeout'] <= 10 for call in ocr.call_args_list))
        self.assertIn('Recognised text', text)
        self.assertIn('first 3', note)

    def test_scanned_pdf_timeout_preserves_manual_note(self):
        with patch('daykeep.extraction.shutil.which', side_effect=lambda name: '/bin/' + name), patch(
                'daykeep.extraction.subprocess.run', side_effect=subprocess.TimeoutExpired('pdftoppm', 15)):
            text, note = _scanned_pdf_text(Path('/tmp/scan.pdf'))
        self.assertEqual(text, '')
        self.assertIn('timed out', note)
        self.assertIn('original is saved', note)


class FinanceTests(unittest.TestCase):
    def test_month_end_anchor(self):
        self.assertEqual(advance_due_date('2026-01-31', 'monthly', 31), '2026-02-28')
        self.assertEqual(advance_due_date('2026-02-28', 'monthly', 31), '2026-03-31')
        self.assertEqual(advance_due_date('2024-02-29', 'yearly', 29), '2025-02-28')

    def test_recurring_suggestion_and_price_change(self):
        repo = Repo()
        result = import_transactions(repo, 'date,description,amount,currency\n2026-08-31,Music,-9.99,GBP\n2026-09-30,Music,-9.99,GBP\n2026-10-31,Music,-10.99,GBP\n')
        self.assertEqual(result['imported'], 3)
        suggestion = result['suggestions'][0]
        self.assertEqual(suggestion['amount_minor'], 1099)
        self.assertEqual(suggestion['price_change_minor'], 100)
        self.assertEqual(suggestion['due_date'], '2026-11-30')
        self.assertEqual(suggestion['recurrence'], 'monthly')

    def test_duplicate_rows_preserved_idempotent_reimport(self):
        repo = Repo()
        data = 'date,description,amount\n01/10/2026,Coffee,-3.50\n01/10/2026,Coffee,-3.50\n'
        first = import_transactions(repo, data)
        self.assertEqual(first['imported'], 2)
        second = import_transactions(repo, data)
        self.assertEqual(second['duplicates'], 2)
        self.assertEqual(len(repo.list('transactions')), 2)

    def test_persistent_increase_stays_a_recurring_subscription(self):
        repo = Repo()
        result = import_transactions(repo, 'date,description,amount\n2026-07-01,Broadband,-29\n2026-08-01,Broadband,-29\n2026-09-01,Broadband,-32\n2026-10-01,Broadband,-32\n')
        self.assertEqual(len(result['suggestions']), 1)
        suggestion = result['suggestions'][0]
        self.assertEqual(suggestion['amount_minor'], 3200)
        self.assertEqual(suggestion['price_change_minor'], 300)
        self.assertEqual(suggestion['evidence_count'], 4)
        self.assertEqual(suggestion['due_date'], '2026-11-01')

    def test_stable_price_regimes_and_decreases(self):
        for amounts, expected in [([29, 29, 32, 32, 34], 200), ([32, 32, 29, 29], -300)]:
            with self.subTest(amounts=amounts):
                repo = Repo()
                data = 'date,description,amount\n' + ''.join(
                    f'2026-{month:02d}-01,Subscription,-{amount}\n'
                    for month, amount in enumerate(amounts, 1))
                suggestion = import_transactions(repo, data)['suggestions'][0]
                self.assertEqual(suggestion['price_change_minor'], expected)

    def test_erratic_periodic_spending_not_suggested(self):
        for amounts in ([29, 31, 32, 32], [29, 29, 32, 32, 29, 29], [29, 29, 60, 60]):
            with self.subTest(amounts=amounts):
                repo = Repo()
                data = 'date,description,amount\n' + ''.join(
                    f'2026-{month:02d}-01,Shopping,-{amount}\n'
                    for month, amount in enumerate(amounts, 1))
                self.assertEqual(import_transactions(repo, data)['suggestions'], [])

    def test_invalid_file_writes_nothing(self):
        repo = Repo()
        with self.assertRaises(ValueError):
            import_transactions(repo, 'date,description,amount\n2026-10-01,Music,-9.99\n2026-11-01,Music,NaN\n')
        self.assertEqual(repo.list('transactions'), [])

    def test_income_and_irregular_shopping_not_suggested(self):
        repo = Repo()
        data = 'date,description,amount\n2026-08-01,Salary,1000\n2026-09-01,Salary,1000\n2026-10-01,Salary,1000\n2026-08-01,Food,-10\n2026-08-04,Food,-12\n2026-10-01,Food,-9\n'
        self.assertEqual(import_transactions(repo, data)['suggestions'], [])


if __name__ == '__main__':
    unittest.main()
