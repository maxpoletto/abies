import io
import json
import sqlite3
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'bin' / 'backup'


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        check=True,
        text=True,
        capture_output=True,
    )


def _make_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute('create table sample(id integer primary key, name text not null)')
    conn.execute('insert into sample(name) values (?)', ('abies',))
    conn.commit()
    conn.close()


def test_backup_creates_compressed_runtime_bundle(tmp_path):
    data_dir = tmp_path / 'data'
    backup_dir = tmp_path / 'backup'
    _make_db(data_dir / 'db.sqlite3')
    inbox_file = data_dir / 'ipso-inbox' / '2026' / '06' / 'session-1' / 'upload.json'
    inbox_file.parent.mkdir(parents=True)
    inbox_file.write_text('{"ok": true}\n', encoding='utf-8')
    tmp_file = inbox_file.with_name('upload.json.tmp')
    tmp_file.write_text('partial', encoding='utf-8')
    photo_file = data_dir / 'observation-media' / '1' / 'photo.jpg'
    photo_file.parent.mkdir(parents=True)
    photo_file.write_bytes(b'jpg')
    photo_tmp = photo_file.with_name('photo.jpg.tmp')
    photo_tmp.write_bytes(b'partial')

    _run(
        '--data-dir', str(data_dir),
        '--backup-dir', str(backup_dir),
        '--instance', 'prod',
        '--reason', 'scheduled',
        '--now', '20260625T210000Z',
    )

    archives = list(backup_dir.glob('abies-prod-20260625T210000Z-scheduled.tar.gz'))
    assert len(archives) == 1
    archive = archives[0]

    extracted_db = tmp_path / 'restore.sqlite3'
    with tarfile.open(archive, 'r:gz') as tar:
        names = set(tar.getnames())
        assert 'manifest.json' in names
        assert 'db.sqlite3' in names
        assert 'ipso-inbox/2026/06/session-1/upload.json' in names
        assert 'ipso-inbox/2026/06/session-1/upload.json.tmp' not in names
        assert 'observation-media/1/photo.jpg' in names
        assert 'observation-media/1/photo.jpg.tmp' not in names
        manifest = json.load(tar.extractfile('manifest.json'))
        assert manifest['sqlite']['integrity_check'] == 'ok'
        assert manifest['contents'] == [
            'db.sqlite3', 'ipso-inbox', 'observation-media',
        ]
        extracted_db.write_bytes(tar.extractfile('db.sqlite3').read())

    conn = sqlite3.connect(extracted_db)
    try:
        assert conn.execute('select name from sample').fetchone() == ('abies',)
        assert conn.execute('pragma integrity_check').fetchone() == ('ok',)
    finally:
        conn.close()


def test_restore_extracts_backup_to_empty_destination(tmp_path):
    data_dir = tmp_path / 'data'
    backup_dir = tmp_path / 'backup'
    _make_db(data_dir / 'db.sqlite3')
    inbox_file = data_dir / 'ipso-inbox' / '2026' / '06' / 'session-1' / 'upload.json'
    inbox_file.parent.mkdir(parents=True)
    inbox_file.write_text('{"ok": true}\n', encoding='utf-8')
    photo_file = data_dir / 'observation-media' / '1' / 'photo.jpg'
    photo_file.parent.mkdir(parents=True)
    photo_file.write_bytes(b'jpg')

    _run(
        '--data-dir', str(data_dir),
        '--backup-dir', str(backup_dir),
        '--instance', 'prod',
        '--now', '20260625T210000Z',
        '--no-prune',
    )
    archive = backup_dir / 'abies-prod-20260625T210000Z-scheduled.tar.gz'
    restore_dir = tmp_path / 'restore'

    _run('--restore', str(archive), '--dest', str(restore_dir))

    assert (restore_dir / 'manifest.json').is_file()
    assert (restore_dir / 'ipso-inbox' / '2026' / '06' / 'session-1' / 'upload.json').read_text(
        encoding='utf-8',
    ) == '{"ok": true}\n'
    assert (restore_dir / 'observation-media' / '1' / 'photo.jpg').read_bytes() == b'jpg'
    conn = sqlite3.connect(restore_dir / 'db.sqlite3')
    try:
        assert conn.execute('select name from sample').fetchone() == ('abies',)
        assert conn.execute('pragma integrity_check').fetchone() == ('ok',)
    finally:
        conn.close()


def test_restore_rejects_unsafe_archive_member(tmp_path):
    archive = tmp_path / 'bad.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        payload = b'bad'
        info = tarfile.TarInfo('../evil')
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--restore', str(archive), '--dest', str(tmp_path / 'restore')],
        text=True,
        capture_output=True,
    )

    assert proc.returncode != 0
    assert 'unsafe backup member path' in proc.stderr
    assert not (tmp_path / 'evil').exists()


def test_prune_keeps_daily_weekly_monthly_and_expires_at_one_year(tmp_path):
    backup_dir = tmp_path / 'backup'
    backup_dir.mkdir()
    now = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
    keep = ('20261213', '20261212', '20261211', '20261210', '20261209', '20261208',
            '20261205', '20261128', '20261121', '20261114',
            '20261031', '20260926', '20260131', '20251227')
    prune = ('20261204', '20261127', '20261107', '20261024', '20260117', '20251214', '20240101')
    for day in keep + prune:
        _touch_archive(backup_dir, 'prod', datetime.strptime(day, '%Y%m%d').replace(hour=21))
    other_instance = _touch_archive(backup_dir, 'dev', now - timedelta(days=900))
    _run('--data-dir', str(tmp_path / 'data'), '--backup-dir', str(backup_dir),
         '--instance', 'prod', '--now', '20261214T210000Z', '--prune-only')
    assert {p.name.split('-')[2][:8] for p in backup_dir.glob('abies-prod-*')} == set(keep)
    assert other_instance.exists()


def test_retention_with_missed_saturday_and_repeated_pruning(tmp_path):
    from apps.base.backups import iter_backup_archives, prune_backups
    start = datetime(2025, 10, 1, 21, tzinfo=timezone.utc)
    for day in range(440):
        now = start + timedelta(days=day)
        if now.weekday() != 5:
            _touch_archive(tmp_path, 'prod', now)
        prune_backups(iter_backup_archives(tmp_path, 'prod'), now)
    kept = iter_backup_archives(tmp_path, 'prod')
    assert all(now - a.created_at < timedelta(days=365) for a in kept)
    assert len(kept) <= 24
    assert {a.created_at.month for a in kept} == set(range(1, 13))
    assert any(a.created_at.weekday() == 4 and (now - a.created_at).days > 7 for a in kept)


def _touch_archive(backup_dir, instance, dt):
    path = _archive_path(backup_dir, instance, dt)
    path.write_text('placeholder', encoding='utf-8')
    return path


def _archive_path(backup_dir, instance, dt):
    return backup_dir / f'abies-{instance}-{dt:%Y%m%dT%H%M%SZ}-scheduled.tar.gz'


def test_missing_database_does_not_expire_last_recovery_copy(tmp_path):
    backup_dir = tmp_path / 'backup'
    backup_dir.mkdir()
    last = _touch_archive(backup_dir, 'prod', datetime(2020, 6, 13, tzinfo=timezone.utc))
    _run('--data-dir', str(tmp_path / 'empty'), '--backup-dir', str(backup_dir),
         '--instance', 'prod', '--reason', 'predeploy', '--allow-missing')
    assert last.exists()
