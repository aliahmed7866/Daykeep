"""Portable backup and validated restore, shared with the Android runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
from zoneinfo import ZoneInfo

from .db import Repository, utcnow

COLLECTIONS = {'items', 'documents', 'watches', 'transactions', 'history', 'notifications', 'mail_imports'}
UPLOAD_NAME = re.compile(r'[0-9a-f]{32}\.(?:pdf|png|jpg|jpeg|txt|eml)\Z')
MAX_TOTAL = 1024 * 1024 * 1024


def restore(archive_path: Path, destination: Path) -> dict:
    import zipfile
    destination = Path(destination).expanduser().absolute()
    if destination.is_symlink() or (destination.exists() and (not destination.is_dir() or any(destination.iterdir()))):
        raise ValueError('Choose a new or empty data directory. Existing data will not be overwritten.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.daykeep-restore-', dir=destination.parent))
    try:
        unpacked = staging / 'source'
        unpacked.mkdir(mode=0o700)
        with zipfile.ZipFile(archive_path) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if len(entries) > 10000 or sum(entry.file_size for entry in entries) > MAX_TOTAL:
                raise ValueError('Backup exceeds the supported archive size.')
            if len(set(names)) != len(names):
                raise ValueError('Backup contains duplicate paths.')
            if 'manifest.json' not in names or 'daykeep.sqlite3' not in names:
                raise ValueError('This is not a Daykeep portable backup.')
            for entry in entries:
                parts = PurePosixPath(entry.filename)
                mode = entry.external_attr >> 16
                if parts.is_absolute() or '..' in parts.parts or '\\' in entry.filename or stat.S_ISLNK(mode):
                    raise ValueError('Backup contains an unsafe file path.')
                root_file = entry.filename in {'manifest.json', 'daykeep.sqlite3'}
                upload_file = len(parts.parts) == 2 and parts.parts[0] == 'uploads' and bool(UPLOAD_NAME.fullmatch(parts.name))
                if not root_file and not upload_file:
                    raise ValueError('Backup contains an unexpected file.')
                limit = 65536 if entry.filename == 'manifest.json' else 64 * 1024 * 1024 if root_file else 12 * 1024 * 1024
                if entry.file_size > limit:
                    raise ValueError('A backup entry exceeds its supported size.')
            manifest = json.loads(archive.read('manifest.json'))
            if not isinstance(manifest, dict) or manifest.get('format') != 'daykeep-backup' or manifest.get('version') != 1:
                raise ValueError('Unsupported backup format or version.')
            for entry in entries:
                target = unpacked.joinpath(*PurePosixPath(entry.filename).parts)
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with archive.open(entry) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                target.chmod(0o600)

        source = sqlite3.connect((unpacked / 'daykeep.sqlite3').as_uri() + '?mode=ro&immutable=1', uri=True)
        try:
            source.execute('PRAGMA trusted_schema=OFF')
            if source.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('The backup database failed its integrity check.')
            objects = source.execute("SELECT type,sql FROM sqlite_master WHERE type IN ('view','trigger') OR sql LIKE '%VIRTUAL TABLE%'").fetchall()
            if objects:
                raise ValueError('The backup database contains unsupported schema objects.')
            rows = source.execute('SELECT collection,id,payload FROM records').fetchall()
            settings_row = source.execute('SELECT payload FROM settings WHERE id=1').fetchone()
            settings = json.loads(settings_row[0]) if settings_row else {}
            timezone = settings.get('timezone', 'Europe/London')
            ZoneInfo(timezone)
            reminder_days = settings.get('reminder_days', [7, 3, 1, 0])
            if not isinstance(reminder_days, list) or any(type(n) is not int or n < 0 or n > 365 for n in reminder_days):
                raise ValueError('The backup has invalid reminder settings.')
            records = []
            for collection, identifier, payload in rows:
                if collection not in COLLECTIONS:
                    continue
                record = json.loads(payload)
                if not isinstance(record, dict) or record.get('id') != identifier:
                    raise ValueError('The backup contains an invalid record.')
                if collection == 'documents':
                    filename = record.get('storage_path', '')
                    if not isinstance(filename, str) or not UPLOAD_NAME.fullmatch(filename):
                        raise ValueError('The backup contains an unsafe document reference.')
                    original = unpacked / 'uploads' / filename
                    if not original.is_file():
                        raise ValueError('The backup is missing an original document.')
                    if record.get('sha256') and hashlib.sha256(original.read_bytes()).hexdigest() != record['sha256']:
                        raise ValueError('An original document failed its integrity check.')
                records.append((collection, record))
            keys = source.execute('SELECT key,notification_id FROM notification_keys').fetchall()
        finally:
            source.close()

        restored = staging / 'restored'
        repo = Repository(restored)
        for collection, record in records:
            # A restored host must never send old unread notifications externally
            # until the owner configures a new integration. Connection settings
            # and authentication are intentionally not imported.
            repo.save(collection, record)
        repo.update_settings({'timezone': timezone, 'reminder_days': reminder_days})
        with repo.connection() as con:
            con.executemany('INSERT OR IGNORE INTO notification_keys VALUES(?,?)', keys)
        for collection, record in records:
            if collection == 'documents':
                target = repo.uploads_dir / record['storage_path']
                shutil.copyfile(unpacked / 'uploads' / record['storage_path'], target)
                target.chmod(0o600)
        with repo.connection() as con:
            con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        if destination.exists():
            destination.rmdir()  # Atomic failure if anything appeared meanwhile.
        os.rename(restored, destination)
        return {'records': len(records), 'documents': sum(c == 'documents' for c, _ in records), 'destination': str(destination)}
    except (sqlite3.Error, json.JSONDecodeError, zipfile.BadZipFile, KeyError) as exc:
        raise ValueError('The backup is invalid or incomplete.') from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def create_archive(repo, destination):
    """Write a new SQLite database containing user records but no auth or secrets."""
    import zipfile
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with repo.lock, tempfile.TemporaryDirectory(prefix='daykeep-backup-') as directory:
        clean = Repository(Path(directory) / 'safe')
        for collection in sorted(COLLECTIONS):
            clean.save_many(collection, repo.list(collection))
        clean.update_settings({key: repo.get_settings()[key] for key in ('timezone', 'reminder_days')})
        with repo.connection() as source, clean.connection() as output:
            keys = source.execute('SELECT key,notification_id FROM notification_keys').fetchall()
            output.executemany('INSERT INTO notification_keys VALUES(?,?)', [(row[0], row[1]) for row in keys])
        with clean.connection() as connection:
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        try:
            with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.write(clean.db_path, 'daykeep.sqlite3')
                archive.writestr('manifest.json', json.dumps({
                    'format': 'daykeep-backup', 'version': 1, 'created_at': utcnow(),
                    'authentication_included': False, 'connection_secrets_included': False,
                }, indent=2))
                for document in repo.list('documents'):
                    path = (repo.uploads_dir / document['storage_path']).resolve()
                    if path.parent != repo.uploads_dir or not path.is_file():
                        raise ValueError('An original document is missing; the backup was not completed.')
                    archive.write(path, 'uploads/' + path.name)
            destination.chmod(0o600)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
    return destination
