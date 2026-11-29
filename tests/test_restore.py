import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from daykeep.db import Repository

SPEC = importlib.util.spec_from_file_location('daykeep_restore', Path(__file__).resolve().parents[1] / 'scripts/restore-backup.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = Repository(self.root / 'original')
        self.original = b'Receipt for a test purchase'
        self.filename = 'a' * 32 + '.txt'
        self.repo.save('documents', {'id': 'a' * 32, 'filename': 'receipt.txt', 'storage_path': self.filename, 'sha256': hashlib.sha256(self.original).hexdigest()})
        self.repo.update_settings({'ntfy_token': 'should-not-restore', 'imap_password': 'also-excluded'})
        self.archive = self.root / 'backup.zip'
        with self.repo.connection() as con:
            con.execute('PRAGMA wal_checkpoint(TRUNCATE)')

    def tearDown(self):
        self.tmp.cleanup()

    def make_archive(self, missing=False, unsafe=False):
        with zipfile.ZipFile(self.archive, 'w') as archive:
            archive.writestr('manifest.json', json.dumps({'format': 'daykeep-backup', 'version': 1}))
            archive.write(self.repo.db_path, 'daykeep.sqlite3')
            if not missing:
                archive.writestr('uploads/' + self.filename, self.original)
            if unsafe:
                archive.writestr('../outside.txt', 'bad')

    def test_restore_records_originals_and_exclude_secrets(self):
        self.make_archive()
        target = self.root / 'restored'
        result = MODULE.restore(self.archive, target)
        restored = Repository(target)
        self.assertEqual(result['documents'], 1)
        self.assertEqual((restored.uploads_dir / self.filename).read_bytes(), self.original)
        self.assertFalse(restored.has_password())
        self.assertEqual(restored.get_settings(include_secrets=True)['ntfy_token'], '')
        self.assertEqual(restored.get_settings(include_secrets=True)['imap_password'], '')

    def test_missing_original_leaves_destination_uncreated(self):
        self.make_archive(missing=True)
        target = self.root / 'restored'
        with self.assertRaisesRegex(ValueError, 'missing'):
            MODULE.restore(self.archive, target)
        self.assertFalse(target.exists())

    def test_existing_installation_and_path_traversal_rejected(self):
        self.make_archive(unsafe=True)
        with self.assertRaisesRegex(ValueError, 'unsafe'):
            MODULE.restore(self.archive, self.root / 'restored')
        self.assertFalse((self.root / 'outside.txt').exists())
        with self.assertRaisesRegex(ValueError, 'overwritten'):
            MODULE.restore(self.archive, self.repo.data_dir)


if __name__ == '__main__':
    unittest.main()
