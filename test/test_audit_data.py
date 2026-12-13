"""The operator inventory must work without refreshing or repairing the instance."""
import json
import os
import subprocess
import sys
from datetime import date
from io import StringIO

import numpy as np
import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.base.models import (
    MapFeature, SatelliteCredentials, SatelliteSeason, TerrainRefresh, TerrainRevision,
)
from apps.bosco import satellite, terrain_queue
from apps.bosco.satellite_credentials import encrypt_secret
from apps.ipso import staging
from apps.ipso.models import IpsoUpload
from test.test_terrain_refresh import polygon, print_map_sources


@pytest.fixture
def data(settings, tmp_path, db):
    settings.DATA_DIR = tmp_path
    settings.IPSO_INBOX_DIR = tmp_path / 'inbox'
    settings.OBSERVATION_MEDIA_DIR = tmp_path / 'photos'
    return tmp_path


def audit():
    output = StringIO()
    with CaptureQueriesContext(connection) as queries:
        call_command('audit_data', stdout=output)
    assert all(q['sql'].lstrip().startswith(('SELECT', 'PRAGMA')) for q in queries)
    return output.getvalue()


def test_audit_reports_inputs_private_backups_and_inbox_errors(data, settings):
    legacy = settings.GEO_DIR
    legacy.mkdir()
    (legacy / 'terreni.geojson').write_text('{}')
    (data / '.pre-sync-test').mkdir()
    (data / '.pre-sync-test' / 'db.sqlite3').write_bytes(b'archive')
    (data / 'canonical').mkdir()
    (data / 'link').symlink_to(data, target_is_directory=True)
    SatelliteCredentials.objects.create(client_id='private-id', encrypted_secret=encrypt_secret('private-key'))
    payload = {'session': {'operator': 'private-name'}, 'records': []}
    upload = IpsoUpload.objects.create(session_id='ok', mode='martellate', schema_version=1,
                                      inbox_path='2026/02/ok', checksum=staging.payload_checksum(payload))
    staging.write_upload_files(upload.inbox_dir, payload, upload.checksum, None)
    IpsoUpload.objects.create(session_id='bad', mode='samples', schema_version=1,
                              inbox_path='/app/data/ipso-inbox/2026/02/bad', checksum='x')
    IpsoUpload.objects.create(session_id='lost', mode='samples', schema_version=1,
                              inbox_path='2026/02/lost', checksum='y', state='imported')
    before = {p: p.read_bytes() for p in data.rglob('*') if p.is_file()}
    report = audit()
    assert '0035 applied' in report and '0 published parcel' in report
    assert 'geo/terreni.geojson' in report and 'keep' in report
    assert '.pre-sync-test' in report and 'canonical' in report
    assert 'Copernicus credentials: configured' in report and 'private-' not in report
    assert 'received: 2 total, 1 verified, 1 invalid path' in report
    assert 'imported: 1 total, 0 verified, 0 invalid path, 1 unreadable' in report
    assert before == {p: p.read_bytes() for p in data.rglob('*') if p.is_file()}
    (upload.inbox_dir / 'upload.sha256').write_text('broken')
    SatelliteCredentials.objects.update(encrypted_secret='invalid')
    report = audit()
    assert 'received: 2 total, 0 verified, 1 invalid path, 1 unreadable' in report
    assert 'Copernicus credentials: unreadable' in report


def test_audit_reuses_worker_checks_and_only_counts_independent_legacy_copies(
        data, settings, parcels, print_map_sources):
    parcel = parcels[0]
    feature = MapFeature.objects.create(parcel=parcel, geometry=polygon())
    flat = settings.SATELLITE_DIR / str(parcel.region.map_key)
    day = '2019-02-01'
    for name in satellite.EXPECTED_TIFFS:
        satellite.save_geotiff(flat / day / name, np.full((8, 8), 123, dtype=np.uint8),
                               (15.99, 37.99, 16.01, 38.01), 8, 8)
    call_command('run_terrain_worker', once=True)
    job = TerrainRefresh.objects.get()
    published = terrain_queue.revision_dir(parcel.region.map_key, job.revision_id)
    old = flat / day
    new = published / day
    (old / 'ndvi.tif').unlink()
    os.link(new / 'ndvi.tif', old / 'ndvi.tif')
    raw = (old / 'b02.tif').read_bytes()
    (old / 'b02.tif').write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    (old / 'extra.tif').write_bytes(b'source')
    (old / 'linked.tif').symlink_to(new / 'b04.tif')
    expected = sum((old / n).stat().st_size for n in satellite.EXPECTED_TIFFS if n not in ('ndvi.tif', 'b02.tif'))
    report = audit()
    assert f'5 duplicate files ({expected} bytes)' in report
    assert '1 hard-linked' in report and '1 different' in report and '1 unmatched' in report
    assert '1 skipped' in report
    assert 'Print context: current' in report
    assert 'Satellite parcel products: current' in report
    assert 'Copernicus credentials: absent' in report
    feature.geometry = polygon(15.98)
    feature.save()
    SatelliteSeason.objects.update_or_create(region=parcel.region, start=date(2020, 1, 1),
                                             defaults={'date': date(2020, 1, 24)})
    (new / 'b04.tif').unlink()
    report = audit()
    assert 'Print context: stale' in report
    assert 'Satellite parcel products: stale' in report
    assert f'outside satellite coverage: {parcel.name}' in report
    assert '2020-01-24' in report and '2019-02-01' in report
    (published / 'manifest.json').write_text('broken')
    assert 'keep legacy imagery' in audit()


def test_audit_does_not_hide_missing_print_revision_behind_a_flat_file(data, settings, parcels):
    region = parcels[0].region
    MapFeature.objects.create(parcel=parcels[0], geometry=polygon())
    old = settings.MAP_CONTEXT_DIR / str(region.map_key)
    old.mkdir(parents=True)
    (old / 'context.json.gz').touch()
    revision = TerrainRevision.objects.create(region=region, manifest={}, fingerprint='x')
    TerrainRefresh.objects.create(region=region, terrain_revision=revision, state='failed',
                                  failure={'kind': 'map_context'})
    report = audit()
    assert 'failed (map_context)' in report
    assert 'Print context: missing' in report
    assert 'standalone' in report and 'keep' in report


@pytest.mark.parametrize('instance', ['local', 'dev', 'prod'])
def test_audit_make_targets_only_run_the_read_only_command(instance):
    output = subprocess.check_output(['make', '-n', f'audit-data-{instance}', 'ABIES_DOCKER_CONTEXT=audit-host'],
                                     text=True)
    assert 'manage.py audit_data' in output
    assert 'migrate' not in output and 'backup' not in output
    if instance == 'local':
        assert 'docker' not in output
    else:
        assert 'docker --context "audit-host" exec "abies-' + instance + '"' in output


def test_audit_distinguishes_live_cache_from_obsolete_tiffs(data, settings):
    from apps.base.models import Region, TerrainDataset, TerrainDatasetRevision, TerrainLayer
    from apps.bosco import terrain_rasters

    active = {'source': 'a' * 64, 'crs': 'EPSG:4326'}
    old = {'source': 'b' * 64, 'crs': 'EPSG:4326'}
    dataset = TerrainDataset.objects.create(name='Test')
    TerrainDatasetRevision.objects.create(dataset=dataset, rasters=[old])
    dataset.current_revision = TerrainDatasetRevision.objects.create(dataset=dataset, rasters=[active])
    dataset.save()
    region = Region.objects.create(name='Test')
    bounds = [16, 38, 17, 39]
    TerrainLayer.objects.create(region=region, fingerprint='a', key='1m',
                                manifest={'sources': [active], 'layer': {'bounds': bounds}})
    root = settings.TERRAIN_DIR / 'prepared'
    root.mkdir(parents=True)
    live = terrain_rasters.prepared_path(active)
    mosaic = terrain_rasters.mosaic_path([active], bounds)
    obsolete = terrain_rasters.prepared_path(old)
    for path in (live, mosaic, obsolete):
        path.touch()
    report = audit()
    assert 'outside active datasets and layers: 1' in report
    assert obsolete.name in report and live.name not in report and mosaic.name not in report
    assert obsolete.exists()
    assert 'Hillshade 1m: incomplete' in report


def test_audit_treats_legacy_map_as_required_until_migrated(data, settings, monkeypatch):
    from django.db.migrations.recorder import MigrationRecorder

    monkeypatch.setattr(MigrationRecorder, 'applied_migrations', lambda self: {})
    report = audit()
    assert '0035 pending' in report
    assert 'Keep geo/terreni.geojson' in report
    assert 'review for archival' not in report


def test_missing_database_is_never_created(tmp_path):
    (tmp_path / 'missing_settings.py').write_text('''
import os
from config.test_settings import *
DATABASES['default']['NAME'] = os.environ['AUDIT_TEST_DB']
''')
    target = tmp_path / 'missing.sqlite3'
    result = subprocess.run([sys.executable, 'manage.py', 'audit_data'], capture_output=True, text=True, env={
        **os.environ, 'PYTHONPATH': str(tmp_path), 'DJANGO_SETTINGS_MODULE': 'missing_settings',
        'AUDIT_TEST_DB': str(target),
    })
    assert result.returncode != 0 and 'No installed Abies database' in result.stderr
    assert not target.exists()


def test_audit_handles_database_between_map_import_and_road_migrations(data, monkeypatch):
    from django.db.migrations.recorder import MigrationRecorder

    monkeypatch.setattr(MigrationRecorder, 'applied_migrations', lambda self: {('base', '0035_map_features')})
    report = audit()
    assert '0035 applied' in report and 'Keep geo/terreni.geojson' in report
    assert 'published parcel' not in report


def test_audit_skips_invalid_satellite_paths_and_damaged_entries(data, regions):
    from apps.base.models import SatelliteRevision

    broken, linked, _ = regions
    for region in regions:
        revision = SatelliteRevision.objects.create(region=region)
        TerrainRefresh.objects.create(region=region, revision=revision)
        folder = terrain_queue.revision_dir(region.map_key, revision.pk)
        folder.mkdir(parents=True)
        if region == broken:
            (folder / 'manifest.json').write_text(json.dumps({'revision': str(revision.pk), 'dates': ['../old']}))
        elif region == linked:
            (folder / 'manifest.json').symlink_to(data / 'outside')
            (data / 'outside').write_text('bad data')
    report = audit()
    assert report.count('keep legacy imagery') == 3
    assert 'Legacy TIFFs' not in report and 'Skipping linked satellite data' in report
