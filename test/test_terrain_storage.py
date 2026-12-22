"""Accepted terrain sources are durable before SQLite references them."""
import hashlib
from io import BytesIO

import pytest

from apps.bosco import terrain_storage as storage
from config import strings as S
from test.test_audit_ordering import audit


pytestmark = pytest.mark.django_db


def test_source_deduplication_and_dataset_history(settings, tmp_path, writer_user):
    settings.TERRAIN_DIR = tmp_path / 'terrain'
    raw = b'validated raster bytes'
    source = storage.store_source(BytesIO(raw))
    assert source.pk == hashlib.sha256(raw).hexdigest()
    assert storage.source_path(source.pk).read_bytes() == raw
    assert storage.store_source(BytesIO(raw)).pk == source.pk
    dataset = storage.accept_dataset('First terrain', [{'source': source.pk, 'filename': 'tile.tif',
                                                       'bounds': [16, 38, 17, 39], 'resolution': 1}],
                                     {'provider': 'MASE'}, writer_user)
    first = dataset.current_revision_id
    storage.accept_dataset('First terrain', [], {'provider': 'Corrected'}, writer_user, dataset=dataset)
    dataset.refresh_from_db()
    assert dataset.current_revision_id != first
    assert dataset.revisions.get(pk=first).rasters[0]['source'] == source.pk
    assert dataset.history.count() == 2
    history = list(dataset.history.order_by('history_id'))
    assert [row.history_type for row in history] == ['+', '~']
    assert [row.current_revision_id for row in history] == [first, dataset.current_revision_id]
    assert all(row.history_user_id == writer_user.pk for row in history)
    assert [event[S.COL_ACTION] for event in audit(settings)
            if event[S.COL_TABLE] == S.TERRAIN_DATASET] == [S.AUDIT_UPDATE, S.AUDIT_INSERT]
    assert storage.dataset_path(first).joinpath('manifest.json').is_file()


def test_first_legacy_dataset_revision_displays_as_acceptance(settings, tmp_path):
    settings.TERRAIN_DIR = tmp_path / 'terrain'
    dataset = storage.accept_dataset('Legacy', [], {})
    dataset.history.update(history_type='~', audit_context=None)
    [event] = [row for row in audit(settings) if row[S.COL_TABLE] == S.TERRAIN_DATASET]
    assert event[S.COL_ACTION] == S.AUDIT_INSERT


def test_sync_failure_never_commits_source(settings, tmp_path, monkeypatch):
    from apps.base.models import TerrainSource

    settings.TERRAIN_DIR = tmp_path / 'terrain'
    def fail(_):
        raise OSError('disk failure')
    monkeypatch.setattr(storage, 'sync_tree', fail)
    with pytest.raises(OSError):
        storage.store_source(BytesIO(b'new data'))
    assert not TerrainSource.objects.exists()


def test_paths_cannot_escape_terrain_store(settings, tmp_path):
    settings.TERRAIN_DIR = tmp_path / 'terrain'
    with pytest.raises(ValueError):
        storage.source_path('../db.sqlite3')
