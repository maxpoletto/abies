"""Stored identity, display labels and audit freshness across workflows."""
from io import StringIO

from django.core.management import call_command
from django.db import transaction
from django.test import Client
from django.urls import reverse

from apps.base.models import Crew, SiteSettings
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_ipso_views import _upload_payload, clear_ipso_upload_rate_limit
from test.test_piano_di_taglio_views import writer_client


def test_defaults_do_not_create_settings_events(writer_client, settings):
    before = read_log(writer_client)
    for page in ('diameter-classes', 'landing-page'):
        assert writer_client.get(f'/api/impostazioni/{page}/data/').status_code == 200
    assert not SiteSettings.objects.exists()
    assert read_log(writer_client) == before
    submit(writer_client, '/api/impostazioni/diameter-classes/save/', diameter_class_mode='shifted_up')
    [event] = changes(writer_client, before, settings)
    assert event[S.COL_TABLE] == S.TABLE_SITE_SETTINGS


def test_rolled_back_history_does_not_invalidate_a_clean_file(writer_client):
    etag, _ = read_log(writer_client)
    with transaction.atomic():
        Crew.objects.create(name='Not committed')
        transaction.set_rollback(True)
    assert writer_client.get('/api/controllo/data/', HTTP_IF_NONE_MATCH=etag).status_code == 304
    Crew.objects.create(name='Committed')
    _, events = read_log(writer_client, etag=etag)
    assert 'Committed' in str(events) and 'Not committed' not in str(events)


def test_only_completed_pages_change_the_log(
        writer_client, parcels, species, settings, tmp_path, clear_ipso_upload_rate_limit):
    settings.IPSO_INBOX_DIR = tmp_path / 'inbox'
    settings.IPSO_SECRET = 'test-token'
    settings.IPSO_UPLOAD_MAX_RECORDS = 1
    data = _upload_payload(parcels, species)
    before = read_log(writer_client)
    device = Client()
    for offset in range(2):
        page = dict(data, offset=offset, total=2, transfer='e' * 64,
                    records=[dict(data['records'][0], client_record_id=str(offset + 1), number=offset + 1)])
        response = device.post(reverse('ipso-upload-page'), page,
                               content_type='application/json', HTTP_AUTHORIZATION='Bearer test-token')
        assert response.status_code == 200
        if offset == 0:
            assert read_log(writer_client) == before
    [event] = changes(writer_client, before, settings)
    assert event[S.COL_ACTION] == S.AUDIT_INSERT
    assert event[S.COL_TABLE] == S.TABLE_IPSO_UPLOAD
    assert f'{S.IPSO_COL_RECORDS}: 2' in event[S.COL_NEW_VALUE]


def test_stage_marks(writer_client, parcels, species, settings, tmp_path):
    settings.IPSO_INBOX_DIR = tmp_path / 'inbox'
    path = tmp_path / 'marks'
    path.mkdir()
    csv_text = (
        f'{S.CSV_COL_DATA},{S.CSV_COL_REGION},{S.CSV_COL_PARCEL},'
        f'{S.CSV_COL_DAMAGED},{S.CSV_COL_NUMBER},{S.CSV_COL_SPECIES},'
        f'{S.CSV_COL_D_CM},{S.CSV_COL_H_M},{S.CSV_COL_H_MEASURED},'
        f'{S.CSV_COL_LAT},{S.CSV_COL_LON},{S.CSV_COL_ACC_M},{S.CSV_COL_OPERATOR}\n'
        '15/06/2026,Capistrano,1,0,1,Abete,42,22.5,0,38.570850,16.300260,2,Test\n'
    )
    (path / '05a42dbc-9d9e-45a3-94f5-3632c64404c5.csv').write_text(csv_text)
    before = read_log(writer_client)
    call_command('stage_marks_uploads', str(path), stdout=StringIO())
    [event] = changes(writer_client, before, settings)
    assert event[S.COL_ACTION] == S.AUDIT_INSERT
