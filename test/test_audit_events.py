"""Stored identity, display labels and audit freshness across workflows."""
from datetime import datetime
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.base.models import Crew, HarvestPlanItem, HarvestPlanItemState, SiteSettings, Survey
from apps.ipso.models import IpsoUpload
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_audit_ordering import audit
from test.test_ipso_views import _post_upload, _upload_payload, clear_ipso_upload_rate_limit
from test.test_mark_bulk_edit import marks, payload
from test.test_piano_di_taglio_views import admin_client, writer_client
from test.test_prelievi_views import TestSaveView as HarvestForm, harvest_fixtures, harvest_plan, open_item
from test.test_sample_bulk_edit import body as batch_body, measurements


def test_defaults_do_not_create_settings_events(writer_client, settings):
    before = read_log(writer_client)
    for page in ('diameter-classes', 'landing-page'):
        assert writer_client.get(f'/api/impostazioni/{page}/data/').status_code == 200
    assert not SiteSettings.objects.exists()
    assert read_log(writer_client) == before
    submit(writer_client, '/api/impostazioni/diameter-classes/save/', diameter_class_mode='shifted_up')
    [event] = changes(writer_client, before, settings)
    assert event[S.COL_TABLE] == S.TABLE_SITE_SETTINGS


def test_contributing_surveys_are_frozen(writer_client, settings):
    from apps.base import hypsometry

    surveys = [Survey.objects.create(name=name) for name in ('Nord', 'Sud')]
    before = read_log(writer_client)
    params = hypsometry.replace_active_set([], source='computed', min_n=10, survey_ids=[s.pk for s in surveys])
    [created] = changes(writer_client, before, settings)
    assert 'Nord' in created[S.COL_NEW_VALUE] and 'Sud' in created[S.COL_NEW_VALUE]
    assert {s['id'] for s in params.history.get().audit_context['surveys']} == {s.pk for s in surveys}
    surveys[0].name = 'Ovest'
    surveys[0].save()
    hypsometry.clear_active_set()
    assert created in audit(settings)


@pytest.mark.parametrize('mark', [True, False])
def test_batch_display_time(writer_client, marks, measurements, settings, mark):
    before = read_log(writer_client)
    if mark:
        submit(writer_client, '/api/piano-di-taglio/mark/bulk-edit/', **payload(marks, {'operator': 'Piero'}))
    else:
        submit(writer_client, '/api/campionamenti/tree/bulk-edit/',
               **batch_body(measurements, recalculate_volumes=True))
    [event] = changes(writer_client, before, settings)
    instant = datetime.fromisoformat(event[S.COL_TIMESTAMP])
    assert event['timestamp_label'] == timezone.localtime(instant).strftime('%Y-%m-%d %H:%M:%S')


def test_same_name_reference_change_survives_rename(writer_client, harvest_fixtures, settings):
    endpoint = '/api/prelievi/save/'
    body = HarvestForm()._base_payload(harvest_fixtures)
    pk = submit(writer_client, endpoint, **body)['row_id']
    original = harvest_fixtures['open_item']
    target = HarvestPlanItem.objects.create(
        harvest_plan=original.harvest_plan, parcel=original.parcel,
        year_planned=original.year_planned, state=HarvestPlanItemState.HARVESTING,
    )
    assert target.pk != original.pk and str(original) == str(target)
    before = read_log(writer_client)
    submit(writer_client, endpoint, **{**body, 'row_id': pk, 'version': 1, 'harvest_plan_item_id': target.pk})
    [event] = changes(writer_client, before, settings, table=S.TABLE_HARVEST)
    assert f'#{original.pk}' in event[S.COL_OLD_VALUE]
    assert f'#{target.pk}' in event[S.COL_NEW_VALUE]
    assert event[S.COL_OLD_VALUE] != event[S.COL_NEW_VALUE]
    target.year_planned += 1
    target.save()
    assert event in audit(settings)


def test_frozen_actor_and_reference_outlive_renames_and_deletes(writer_user, settings):
    writer_user.first_name = 'Original'
    writer_user.save()
    survey = Survey.objects.create(name='Initial survey')
    upload = IpsoUpload(
        mode='samples', target_type='survey', target_id=survey.pk, session_id='original',
        checksum='a' * 64, schema_version=1, inbox_path='/tmp/original',
    )
    upload._history_user = writer_user
    upload.save()
    [event] = [row for row in audit(settings) if row[S.COL_TABLE] == S.TABLE_IPSO_UPLOAD]
    assert event[S.COL_USER] == 'Original'
    assert survey.name in event[S.COL_NEW_VALUE]
    writer_user.first_name = 'Changed'
    writer_user.save()
    survey.delete()
    writer_user.delete()
    assert event in audit(settings)


def test_rolled_back_history_does_not_invalidate_a_clean_file(writer_client):
    etag, _ = read_log(writer_client)
    with transaction.atomic():
        Crew.objects.create(name='Not committed')
        transaction.set_rollback(True)
    assert writer_client.get('/api/controllo/data/', HTTP_IF_NONE_MATCH=etag).status_code == 304
    Crew.objects.create(name='Committed')
    _, events = read_log(writer_client, etag=etag)
    assert 'Committed' in str(events) and 'Not committed' not in str(events)


def test_ipso_lifecycle_updates_warm_log(
        writer_client, admin_client, parcels, species, settings, tmp_path, clear_ipso_upload_rate_limit):
    settings.IPSO_INBOX_DIR = tmp_path / 'inbox'
    settings.IPSO_SECRET = 'test-token'
    before = read_log(admin_client)
    session = _upload_payload(
        parcels, species, mode='free_survey', record_overrides={'number': 1, 'preserved': False},
    )
    response = _post_upload(Client(), session)
    assert response.status_code == 200
    upload = IpsoUpload.objects.get()
    [event] = changes(admin_client, before, settings)
    assert event[S.COL_ACTION] == S.AUDIT_INSERT and not event[S.COL_USER]
    assert upload.operator in event[S.COL_NEW_VALUE]
    for who, action, fields in [
        (admin_client, 'mode', {'mode': 'martellate'}),
        (writer_client, 'reject', {'reason': 'Duplicato'}),
        (admin_client, 'delete', {}),
    ]:
        before = read_log(admin_client)
        submit(who, f'/api/ipso/uploads/{upload.pk}/{action}/', **fields)
        [event] = changes(admin_client, before, settings)
        assert event[S.COL_USER] == ('testwriter' if action == 'reject' else 'testadmin')
        assert event[S.COL_ACTION] == (S.AUDIT_DELETE if action == 'delete' else S.AUDIT_UPDATE)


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
