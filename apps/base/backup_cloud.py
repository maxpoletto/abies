"""OneDrive state is local to the installation, outside archives and mirrors."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

from cryptography.fernet import InvalidToken

from apps.base.backups import (
    isoformat_z, iter_backup_archives, parse_archive, prune_backups,
)
from apps.base.file_io import fsync_directory
from apps.base.onedrive import DriveError, OneDrive
from apps.base.secrets import installation_cipher


class BackupStore:
    def __init__(self, data_dir, instance, secret):
        self.instance = instance
        self.directory = data_dir / '.backup' / instance
        self.file = self.directory / 'onedrive.json'
        self.secret = secret

    @contextmanager
    def lock(self):
        # A long transfer must never hold a SQLite transaction or stall Gunicorn.
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / 'lock').open('ab') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise DriveError('busy') from None
            yield

    def read(self):
        try:
            return json.loads(self.file.read_text())
        except FileNotFoundError:
            return {'version': 0}

    def save(self, state):
        with tempfile.NamedTemporaryFile(mode='w', dir=self.directory, delete=False) as tmp:
            try:
                json.dump(state, tmp)
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(tmp.name, self.file)
                fsync_directory(self.directory)
            finally:
                Path(tmp.name).unlink(missing_ok=True)

    def cipher(self):
        if not self.secret:
            raise DriveError('key')
        return installation_cipher(self.secret, b'abies/onedrive/v1/' + self.instance.encode())

    def seal(self, credentials):
        return self.cipher().encrypt(json.dumps(credentials).encode()).decode()

    def credentials(self, state):
        try:
            return json.loads(self.cipher().decrypt(state['credentials'].encode()))
        except InvalidToken:
            raise DriveError('key') from None

    def connect(self, config, version, *, now=None):
        with self.lock():
            state = self.read()
            if version != state['version']:
                raise DriveError('stale')
            if config is None:
                self.save({'version': version + 1})
                return

            # A key rotation preserves the history of the same destination.
            previous = {}
            if 'credentials' in state:
                try:
                    previous = self.credentials(state)
                except DriveError:
                    pass  # Reconfigure after a change of installation key.
            if any(previous.get(k) != config[k] for k in ('drive_id', 'folder')):
                state = {}
            if state.get('frequency') != config['frequency']:
                state['start'] = isoformat_z(now or datetime.now(timezone.utc))
            state.update(version=version + 1, path=config['path'],
                         frequency=config['frequency'], credentials=self.seal(config))
            state.pop('error', None)
            self.save(state)


def maintain(store, backup_dir, now, *, scheduled):
    """Local expiry never depends on cloud credentials, quota or connectivity."""
    deleted = prune_backups(iter_backup_archives(backup_dir, store.instance), now)
    if not scheduled or not store.file.exists():
        return deleted
    with store.lock():
        state = store.read()
        if 'credentials' not in state:
            return deleted
        try:
            config = store.credentials(state)
            drive = OneDrive(config)
            archives = iter_backup_archives(backup_dir, store.instance)
            _transfer(store, state, drive, config['folder'], archives, now)
        except DriveError as exc:
            state['error'] = str(exc)
            store.save(state)
            raise
    return deleted


def _transfer(store, state, drive, folder, archives, now):
    inventory = drive.inventory(folder)
    old = state.get('remote', {})
    remote = {}
    for name, item in inventory.items():
        if not parse_archive(name, store.instance):
            continue
        previous = old.get(name, {})
        receipt = {'size': item['size'], 'id': item['id'], 'tag': item.get('eTag')}
        if receipt['tag'] and all(previous.get(k) == v for k, v in receipt.items()):
            receipt = previous
        remote[name] = receipt
    state.update(remote=remote, checked_at=isoformat_z(now))
    # Forget receipts once local copies expire. Never recreate a verified
    # archive that the owner has since removed from Microsoft 365.
    completed = set(state.get('completed', ())) & {a.path.name for a in archives}
    state['completed'] = sorted(completed)
    for archive in reversed(archives):
        name = archive.path.name
        if (name in completed or archive.reason != 'scheduled'
                or isoformat_z(archive.created_at) < state['start'] or archive.created_at > now
                or state['frequency'] == 'weekly' and archive.created_at.weekday() != 5):
            continue
        item = inventory.get(name)
        with archive.path.open('rb') as source:
            digest = hashlib.file_digest(source, 'sha256').hexdigest()
        if item is None:
            item = drive.upload(folder, archive.path)
        if item['size'] != archive.size:
            raise DriveError('verification')
        if remote.get(name, {}).get('sha256') != digest:
            # Graph doesn't supply SHA-256. Check the actual downloaded bytes.
            if drive.checksum(item) != digest:
                raise DriveError('verification')
            remote[name] = {'size': item['size'], 'id': item['id'], 'tag': item.get('eTag'),
                            'sha256': digest}
        state['completed'].append(name)
        state['sent'] = state.get('sent', 0) + 1
        store.save(state)
    state.pop('error', None)
    store.save(state)
