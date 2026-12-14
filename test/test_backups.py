"""The Backup tab only exposes archives of this installation to admins."""
from datetime import datetime, timedelta, timezone

import pytest

URL = '/api/impostazioni/backup/'
SATURDAY = 'abies-prod-20261212T220000Z-scheduled.tar.gz'


@pytest.fixture
def installation(settings, tmp_path):
    settings.DATA_DIR = tmp_path / 'data'
    settings.DATA_DIR.mkdir()
    settings.BACKUP_DIR = tmp_path / 'backup'
    settings.BACKUP_DIR.mkdir()
    settings.ABIES_INSTANCE = 'prod'
    return settings


@pytest.mark.parametrize('role', ['admin', 'writer', 'reader'])
def test_backup_access(role, request, client, installation):
    client.force_login(request.getfixturevalue(role + '_user'))
    shell = client.get('/impostazioni?scheda=backup').content.decode()
    assert ('id="settings-backup"' in shell) == (role == 'admin')
    assert ('?scheda=backup"' in shell) == (role == 'admin')
    assert client.get(URL).status_code == (200 if role == 'admin' else 403)
    if role != 'admin':
        assert client.post(URL, {'action': 'disconnect'}, content_type='application/json').status_code == 403


def test_local_inventory(client, admin_user, installation):
    client.force_login(admin_user)
    backup = installation.BACKUP_DIR
    (backup / SATURDAY).write_bytes(b'abc')
    (backup / SATURDAY.replace('prod', 'dev')).write_bytes(b'other')
    (backup / SATURDAY.replace('1212', '1232')).touch()
    (backup / SATURDAY.replace('1212', '1210')).mkdir()
    (backup / SATURDAY.replace('1212', '1211')).symlink_to(backup / SATURDAY)
    (backup / (SATURDAY + '.tmp')).touch()
    (backup / 'abies-prod-20261213T020000Z-predeploy.tar.gz').write_bytes(b'defg')
    response = client.get(URL)
    assert 'no-store' in response['Cache-Control']
    data = response.json()
    assert not data['connected']
    assert [(row['created_at'], row['reason'], row['local_bytes']) for row in data['archives']] == [
        ('2026-12-13T02:00:00Z', 'predeploy', 4),
        ('2026-12-12T22:00:00Z', 'scheduled', 3),
    ]
    assert str(backup) not in response.content.decode()


def _archive(installation, day, reason='scheduled'):
    path = installation.BACKUP_DIR / f'abies-prod-{day}T220000Z-{reason}.tar.gz'
    path.write_bytes(path.name.encode())
    return path


NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


class Drive:
    """Only supports create, list and read. No delete/overwrite on the remote."""

    def __init__(self):
        self.files = {}
        self.sent = []

    def inventory(self, folder):
        return {name: {'id': name, 'size': len(content), 'eTag': str(hash(content))}
                for name, content in self.files.items()}

    def upload(self, folder, path):
        assert path.name not in self.files
        self.sent.append(path.name)
        self.files[path.name] = path.read_bytes()
        return self.inventory(folder)[path.name]

    def checksum(self, item):
        import hashlib
        return hashlib.sha256(self.files[item['id']]).hexdigest()


@pytest.fixture
def configured(installation, monkeypatch):
    from apps.base import backup_cloud as cloud
    store = cloud.BackupStore(installation.DATA_DIR, 'prod', installation.SECRET_KEY)
    store.connect(dict(client_id='123', client_secret='secret-value', tenant='example.org',
                       drive_id='drive-id', folder='folder-id', path='prod/backups',
                       app_folder=False, frequency='weekly'), 0, now=NOW - timedelta(days=15))
    drive = Drive()
    monkeypatch.setattr(cloud, 'OneDrive', lambda *args: drive)
    return store, drive


def test_weekly_copy_reconciles_without_recreating_user_deletions(client, admin_user, installation, configured):
    from apps.base import backup_cloud as cloud
    store, drive = configured
    newest, previous, third, ancient = [_archive(installation, day) for day in
                                       ('20261212', '20261205', '20261128', '20260103')]
    daily = _archive(installation, '20261213')
    weekday = _archive(installation, '20261201')
    predeploy = _archive(installation, '20261128', 'predeploy')
    other = installation.BACKUP_DIR / SATURDAY.replace('prod', 'dev')
    other.touch()
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert set(drive.sent) == {newest.name, previous.name}
    assert set(installation.BACKUP_DIR.iterdir()) == {newest, previous, third, ancient, daily, other}
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert len(drive.sent) == 2
    client.force_login(admin_user)
    response = client.get(URL)
    data = response.json()
    assert data['connected'] and data['path'] == 'prod/backups'
    assert 'secret-' not in response.content.decode()
    assert data['verified'] == data['sent'] == 2
    assert len(data['archives']) == 5
    assert sum(bool(a['local_bytes']) for a in data['archives']) == 5
    assert sum(bool(a['remote_bytes']) for a in data['archives']) == 2
    del drive.files[newest.name]
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert client.get(URL).json()['verified'] == 1
    assert newest.name not in drive.files
    assert not predeploy.exists()
    assert not weekday.exists()


def test_existing_copy_requires_byte_for_byte_match(installation, configured):
    from apps.base import backup_cloud as cloud
    store, drive = configured
    oldest = _archive(installation, '20261205')
    _archive(installation, '20261212')
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=False)
    assert oldest.exists() and not drive.sent
    drive.files[oldest.name] = b'?' * oldest.stat().st_size
    with pytest.raises(cloud.DriveError, match='verification'):
        cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert oldest.exists()
    assert oldest.name not in drive.sent
    assert store.read()['error'] == 'verification'
    drive.files[oldest.name] = oldest.read_bytes()
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert oldest.exists()
    assert oldest.name not in drive.sent


def test_upload_failure_and_wrong_key_preserve_files(installation, configured, monkeypatch):
    from apps.base import backup_cloud as cloud
    store, drive = configured
    expired = _archive(installation, '20251201')
    paths = [_archive(installation, d) for d in ('20261212', '20261205', '20260103')]

    def outage(*args):
        raise cloud.DriveError('quota')

    monkeypatch.setattr(drive, 'upload', outage)
    with pytest.raises(cloud.DriveError, match='quota'):
        cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert not expired.exists()
    wrong = cloud.BackupStore(installation.DATA_DIR, 'prod', 'wrong')
    with pytest.raises(cloud.DriveError):
        cloud.maintain(wrong, installation.BACKUP_DIR, NOW, scheduled=True)
    assert all(p.exists() for p in paths)
    assert all(b'secret-' not in p.read_bytes() for p in installation.DATA_DIR.rglob('*') if p.is_file())


def post(client, **payload):
    return client.post(URL, payload, content_type='application/json')


CONFIG = {
    'tenant': 'example.onmicrosoft.com', 'client_id': '12cde300-05cc-44d4-9007-00a42bfecdef',
    'client_secret': 'secret-value', 'drive_id': 'b!library', 'path': 'Backups/Prod',
    'app_folder': False, 'frequency': 'weekly',
}


def test_admin_setup_rotation_and_disconnect(client, admin_user, installation, monkeypatch):
    from apps.base import onedrive
    from apps.base.backup_cloud import BackupStore
    checks = []

    def check(self):
        checks.append(self.config)
        return 'folder-id'

    monkeypatch.setattr(onedrive.OneDrive, 'check_folder', check)
    store = BackupStore(installation.DATA_DIR, 'prod', installation.SECRET_KEY)
    client.force_login(admin_user)
    response = post(client, action='test', version=0, **CONFIG)
    assert response.status_code == 200 and not store.file.exists()
    saved = post(client, action='save', version=0, **CONFIG)
    assert saved.status_code == 200
    assert saved.json()['connected']
    assert len(checks) == 2
    assert 'secret-value' not in store.file.read_text()
    assert 'secret-value' not in saved.content.decode()
    assert 'secret-value' not in client.get(URL).content.decode()
    assert saved.json()['drive_id'] == CONFIG['drive_id']
    assert store.file.stat().st_mode & 0o777 == 0o600
    assert not BackupStore(installation.DATA_DIR, 'dev', installation.SECRET_KEY).file.exists()
    assert post(client, action='disconnect', version=0).status_code == 409
    rotated = dict(CONFIG, client_secret='rotated')
    assert post(client, action='save', version=1, **rotated).status_code == 200
    blank = dict(CONFIG, client_secret='')
    assert post(client, action='test', version=2, **blank).status_code == 200
    assert checks[-1]['client_secret'] == 'rotated'
    assert post(client, action='save', version=2, **dict(blank, tenant='another.org')).status_code == 400
    with store.lock():
        assert post(client, action='disconnect', version=2).status_code == 409
    assert post(client, action='disconnect', version=2).status_code == 200
    assert store.read() == {'version': 3}


@pytest.mark.parametrize('bad', [
    {'frequency': 'all'}, {'tenant': '../../evil'}, {'tenant': 'common'}, {'tenant': 'example.org/other'},
    {'client_id': ''}, {'drive_id': '../other'}, {'path': '../Folder'}, {'path': 'folder//other'},
    {'path': 'https://bad.example.org'}, {'path': 'a/b?skip'}, {'client_secret': []},
    {'client_secret': ''}, {'app_folder': 'false'},
])
def test_invalid_settings_do_not_contact_graph(client, admin_user, installation, bad, monkeypatch):
    from apps.base import onedrive
    monkeypatch.setattr(onedrive.OneDrive, 'check_folder', lambda *args: pytest.fail('called Graph'))
    client.force_login(admin_user)
    assert post(client, action='save', version=0, **{**CONFIG, **bad}).status_code == 400


def test_rejected_connection_preserves_current_destination(client, admin_user, installation,
                                                           configured, monkeypatch):
    from apps.base import onedrive
    store, _ = configured

    def reject(*args):
        raise onedrive.DriveError('permission')

    monkeypatch.setattr(onedrive.OneDrive, 'check_folder', reject)
    client.force_login(admin_user)
    response = post(client, action='save', version=1, **CONFIG)
    assert response.status_code == 502
    assert 'secret-' not in response.content.decode()
    assert store.read()['path'] == 'prod/backups'


def test_nightly_copies_exclude_deploys_and_older_archives(installation, configured):
    from apps.base import backup_cloud as cloud
    store, drive = configured
    config = store.credentials(store.read())
    store.connect(dict(config, frequency='nightly'), 1, now=NOW - timedelta(days=1))
    _archive(installation, '20261213', 'predeploy')
    _archive(installation, '20261212')
    newest = _archive(installation, '20261213')
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=False)
    assert not drive.sent
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert drive.sent == [newest.name]


def test_recent_deployment_does_not_mask_missing_nightly(client, admin_user, installation):
    client.force_login(admin_user)
    today = datetime.now(timezone.utc)
    _archive(installation, today.strftime('%Y%m%d'), 'predeploy')
    _archive(installation, (today - timedelta(days=4)).strftime('%Y%m%d'))
    assert client.get(URL).json()['overdue']
    _archive(installation, (today - timedelta(days=1)).strftime('%Y%m%d'))
    assert not client.get(URL).json()['overdue']


def test_scheduled_command_copies_restorable_archive_without_credentials(installation, configured, monkeypatch, tmp_path):
    import runpy
    import sqlite3
    import sys
    import tarfile
    from pathlib import Path

    _, drive = configured
    script = Path(__file__).resolve().parents[1] / 'bin' / 'backup'
    with sqlite3.connect(installation.DATA_DIR / 'db.sqlite3') as db:
        db.execute('CREATE TABLE example(value TEXT)')
        db.execute("INSERT INTO example VALUES ('captured')")
    db.close()
    monkeypatch.setenv('DJANGO_SECRET_KEY', installation.SECRET_KEY)
    monkeypatch.setattr(sys, 'argv', [
        str(script), '--instance', 'prod', '--data-dir', str(installation.DATA_DIR),
        '--backup-dir', str(installation.BACKUP_DIR), '--now', '20261212T220000Z',
    ])
    backup = runpy.run_path(str(script))
    assert backup['main']() == 0
    assert drive.sent == [SATURDAY]
    download = tmp_path / 'download.tar.gz'
    download.write_bytes(drive.files[SATURDAY])
    with tarfile.open(download) as tar:
        assert not any('.backup' in name for name in tar.getnames())
    destination = tmp_path / 'restore'
    backup['restore_backup'](download, destination)
    with sqlite3.connect(destination / 'db.sqlite3') as db:
        assert db.execute('SELECT value FROM example').fetchone() == ('captured',)
    db.close()


def test_partial_upload_then_retry_without_duplicate(installation, configured, monkeypatch):
    from apps.base import backup_cloud as cloud
    store, drive = configured
    archive = _archive(installation, '20261212')
    checksum = drive.checksum

    def interrupted(*args):
        raise cloud.DriveError('network')

    monkeypatch.setattr(drive, 'checksum', interrupted)
    with pytest.raises(cloud.DriveError, match='network'):
        cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert not store.read().get('sent')
    monkeypatch.setattr(drive, 'checksum', checksum)
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert drive.sent == [archive.name]
    assert store.read()['sent'] == 1
    drive.files[archive.name] = b'tampered'
    cloud.maintain(store, installation.BACKUP_DIR, NOW, scheduled=True)
    assert 'sha256' not in store.read()['remote'][archive.name]
    assert drive.files[archive.name] == b'tampered'
