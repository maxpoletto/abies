"""Destructive observation and Ipso operations retain compact field evidence."""
from uuid import uuid4

from django.test import Client
from django.urls import reverse

from apps.base.models import Observation, ObservationCategory
from apps.ipso.models import IpsoUpload
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_audit_ordering import audit
from test.test_bosco_views import _stored_observation_photo
from test.test_cartography import walk, write
from test.test_ipso_views import _harvest_item, _post_upload, _upload_payload, clear_ipso_upload_rate_limit
from test.test_piano_di_taglio_views import writer_client


def test_observation_archive_restore_delete(writer_client, regions, settings, tmp_path):
    settings.OBSERVATION_MEDIA_DIR = tmp_path
    region = regions[0]
    obs = Observation.objects.create(region=region, date='2026-07-25', text='Wind', lat=38.5, lon=16.3)
    category = ObservationCategory.objects.create(name='Vento')
    obs.categories.add(category)
    photo = _stored_observation_photo(tmp_path, obs, 'private-name.jpg', b'photo', 'c' * 64)
    events = []
    for version, archive in enumerate((True, False, None), start=1):
        before = read_log(writer_client)
        data = {'row_id': obs.pk, 'version': version}
        action = 'delete' if archive is None else 'archive'
        if archive is not None:
            data['archived'] = archive
        submit(writer_client, f'/api/bosco/observations/{action}/', **data)
        [event] = changes(writer_client, before, settings)
        expected = S.AUDIT_DELETE if archive is None else S.AUDIT_ARCHIVE if archive else S.AUDIT_RESTORE
        assert event[S.COL_ACTION] == expected
        assert 'Vento' in str(event) and f'{S.COL_PHOTO_COUNT}: #{photo.pk}' in str(event)
        assert photo.checksum not in str(event) and 'private-name' not in str(event)
        stored = obs.history.first().audit_context['observation']
        assert stored['photos'][0]['checksum'] == photo.checksum
        assert stored['categories'] == [{'id': category.pk, 'name': 'Vento'}]
        events.append(event)
    assert not Observation.objects.filter(pk=obs.pk).exists()
    category.delete()
    rebuilt = audit(settings)
    assert all(event in rebuilt for event in events)


def test_walk_import_and_forget_after_inbox_cleanup(client, admin_user, regions, walk, settings):
    region = regions[0]
    before = read_log(client)
    response = write(client, region, 'import', upload_id=walk.pk, name='Pista corretta')
    assert response.status_code == 200
    source = response.json()['source_id']
    [imported] = changes(client, before, settings)
    client.force_login(admin_user)
    submit(client, reverse('ipso-upload-delete', args=[walk.pk]))
    before = read_log(client)
    assert write(client, region, 'forget', source_id=source).status_code == 200
    [deleted] = changes(client, before, settings)
    assert deleted[S.COL_ACTION] == S.AUDIT_DELETE
    assert deleted[S.COL_USER] == admin_user.username
    assert imported[S.COL_TABLE] == S.TABLE_IPSO_UPLOAD
    assert f'{S.IPSO_COL_RECORDS}: 3' in imported[S.COL_NEW_VALUE]
    for text in [imported[S.COL_NEW_VALUE], deleted[S.COL_OLD_VALUE]]:
        assert 'Pista corretta' in text and region.name in text and walk.session_id in text
        assert f'#{source}' in text and f'{S.AUDIT_POINTS}: 5' in text
        assert text.count(f'{S.IPSO_COL_RECORDS}:') <= 1
        assert 'Cancello' not in text and '38.01' not in text
    region.name = 'Renamed'
    region.save()
    rebuilt = audit(settings)
    assert imported in rebuilt and deleted in rebuilt


def test_ipso_failure_and_conflict_refresh_the_log(
        writer_client, writer_user, parcels, species, settings, tmp_path, clear_ipso_upload_rate_limit):
    settings.IPSO_INBOX_DIR = tmp_path / 'inbox'
    settings.IPSO_SECRET = 'test-token'
    data = _upload_payload(parcels, species)
    assert _post_upload(Client(), data).status_code == 200
    upload = IpsoUpload.objects.get()
    before = read_log(writer_client)
    response = writer_client.post(
        reverse('ipso-upload-import-martellate', args=[upload.pk]),
        {'harvest_plan_item_id': 999999, 'nonce': uuid4().hex}, content_type='application/json',
    )
    assert response.status_code == 400
    upload.refresh_from_db()
    [failure] = changes(writer_client, before, settings)
    assert upload.error_summary and upload.error_summary in failure[S.COL_NEW_VALUE]
    assert failure[S.COL_USER] == writer_user.username
    before = read_log(writer_client)
    data['records'][0]['d_cm'] = 43
    assert _post_upload(Client(), data).status_code == 409
    [conflict] = changes(writer_client, before, settings)
    assert S.IPSO_ERR_DUPLICATE_SESSION_CONTENT in conflict[S.COL_NEW_VALUE]
    assert not conflict[S.COL_USER]
    before = read_log(writer_client)
    assert _post_upload(Client(), data).status_code == 409
    assert read_log(writer_client) == before


def test_ipso_marks_summary_only(writer_client, parcels, species, settings, tmp_path, clear_ipso_upload_rate_limit):
    settings.IPSO_INBOX_DIR = tmp_path / 'inbox'
    settings.IPSO_SECRET = 'test-token'
    item = _harvest_item(parcels)
    data = _upload_payload(parcels, species)
    assert _post_upload(Client(), data).status_code == 200
    upload = IpsoUpload.objects.get()
    before = read_log(writer_client)
    submit(writer_client, reverse('ipso-upload-import-martellate', args=[upload.id]), harvest_plan_item_id=item.pk)
    events = changes(writer_client, before, settings)
    [imported] = [e for e in events if e[S.COL_TABLE] == S.TABLE_IPSO_UPLOAD]
    assert S.AUDIT_IMPORTED_COUNT.format(1) in imported[S.COL_NEW_VALUE]
    assert not any(e[S.COL_TABLE] == S.AUDIT_MARK_METADATA for e in events)
    assert 'accepted_record_ids' not in str(imported)
