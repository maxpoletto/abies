"""Readers see account changes without private email or credential values."""
from uuid import uuid4

import pytest
from django.contrib.auth.models import update_last_login
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.base.models import LoginMethod, ParcelPlanDetail, User
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_audit_ordering import audit
from test.test_piano_di_taglio_views import writer_client
from test.test_user_concurrency import admin_client, payload, post


def test_satellite_removal_is_distinct_and_redacted(admin_client, settings):
    from test.test_satellite_credentials import post as save_credentials
    before = read_log(admin_client)
    for version in [0, 1]:
        assert save_credentials(admin_client, action='save', version=version,
                                client_id='private-id', client_secret=f'private-key{version}').status_code == 200
    assert save_credentials(admin_client, action='remove', version=2).status_code == 200
    events = changes(admin_client, before, settings, table=S.SATELLITE_CREDENTIALS)
    assert len(events) == 3
    assert 'private-' not in str(events)
    assert sum(S.AUDIT_CREDENTIALS_REMOVED in e[S.COL_NEW_VALUE] for e in events) == 1


def test_password_change_retains_only_the_event(writer_user, admin_client, settings):
    before = read_log(admin_client)
    secret = 'Not-a-real-password_887/'
    response = post(admin_client, payload(writer_user, password1=secret, password2=secret))
    assert response.status_code == 200
    writer_user.refresh_from_db()
    [edit] = changes(admin_client, before, settings, table=S.TABLE_USER)
    assert S.PASSWORD_CHANGED in edit[S.COL_NEW_VALUE]
    assert writer_user.username in edit[S.COL_OLD_VALUE]
    assert writer_user.check_password(secret)
    saved = writer_user.history.first()
    assert saved.password_changed
    assert not hasattr(saved, 'password')
    assert secret not in str(edit) and writer_user.password not in str(edit)
    before = read_log(admin_client)
    update_last_login(None, writer_user)
    assert read_log(admin_client) == before
    assert writer_user.history.first() == saved


def test_own_password_change_updates_other_readers(writer_client, writer_user, admin_client, settings):
    before = read_log(admin_client)
    password = 'A different test password 123'
    submit(writer_client, '/api/impostazioni/password/', current_password='testpass123!',
           password1=password, password2=password)
    [edit] = changes(admin_client, before, settings)
    assert edit[S.COL_USER] == writer_user.username
    assert edit[S.COL_NEW_VALUE] == S.PASSWORD_CHANGED
    assert password not in str(edit)


@pytest.mark.parametrize('method', [LoginMethod.OAUTH, LoginMethod.PASSWORD])
def test_email_and_name_change_are_visible_without_email_or_false_password(
        method, admin_client, settings):
    email = 'private-from@example.com'
    target = User.objects.create_user(username=email if method == LoginMethod.OAUTH else 'target',
                                      email=email, login_method=method)
    before = read_log(admin_client)
    assert post(admin_client, payload(target, first_name='Claudia')).status_code == 200
    [edit] = changes(admin_client, before, settings, table=S.TABLE_USER)
    assert 'Claudia' in edit[S.COL_NEW_VALUE]
    assert email not in str(edit) and S.PASSWORD_CHANGED not in str(edit)
    target.refresh_from_db()
    before = read_log(admin_client)
    new_email = 'private-to@example.com'
    assert post(admin_client, payload(target, email=new_email)).status_code == 200
    [edit] = changes(admin_client, before, settings, table=S.TABLE_USER)
    assert S.AUDIT_EMAIL_CHANGED in edit[S.COL_NEW_VALUE]
    assert email not in str(edit) and new_email not in str(edit) and S.PASSWORD_CHANGED not in str(edit)


@pytest.mark.django_db(transaction=True)
def test_upgrade_preserves_meaningful_events_and_seeds_rotations(settings):
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [('base', '0061_archive_observations')]
    executor.migrate(previous)
    try:
        apps = executor.loader.project_state(previous).apps
        history = apps.get_model('base', 'HistoricalUser')
        now = timezone.now()
        for i, value in enumerate(['old', 'new', 'new', '!unused1', '!unused2']):
            history.objects.create(id=42, username='previous', history_type='~' if i else '+',
                                   date_joined=now, history_date=now, password=value,
                                   login_method='oauth' if i > 2 else 'password')
        eclass = apps.get_model('base', 'Eclass').objects.create(name='Z', coppice=True)
        region = apps.get_model('base', 'Region').objects.create(name='Upgrade', map_key=uuid4())
        parcel = apps.get_model('base', 'Parcel').objects.create(
            region=region, name='1', eclass=eclass, area_ha=1, intervention_interval=18, standards_per_ha=75)
        plan = apps.get_model('base', 'HarvestPlan').objects.create(name='Old', year_start=2026, year_end=2030)
        detail = apps.get_model('base', 'HarvestDetail').objects.create(interval=18, description='Coppice')
        apps.get_model('base', 'ParcelPlanDetail').objects.create(
            harvest_plan=plan, parcel=parcel, harvest_detail=detail)
        MigrationExecutor(connection).migrate(latest)
        events = User.history.filter(id=42).order_by('history_id')
        assert [event.password_changed for event in events] == [False, True, False, False, False]
        assert all('password' not in values for values in events.values())
        assert not any(e[S.COL_TABLE] == S.TABLE_PARCEL_PLAN_DETAIL for e in audit(settings))
        link = ParcelPlanDetail.objects.get()
        from apps.base.models import HarvestDetail
        link.harvest_detail = HarvestDetail.objects.create(interval=20, description='Revised')
        link.save()
        [edit] = [e for e in audit(settings) if e[S.COL_TABLE] == S.TABLE_PARCEL_PLAN_DETAIL]
        assert '18' in edit[S.COL_OLD_VALUE] and '20' in edit[S.COL_NEW_VALUE]
    finally:
        MigrationExecutor(connection).migrate(latest)
