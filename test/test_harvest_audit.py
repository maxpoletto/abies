"""The allocation and rotation can change even when the total stays the same."""
import pytest

from apps.base.models import Parcel, ParcelPlanDetail
from apps.prelievi import views
from apps.prelievi.models import Harvest, HarvestTractor
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_audit_ordering import audit
from test.test_piano_di_taglio_views import _post_plan_csv_import, plan, planned_item, writer_client
from test.test_prelievi_views import (
    TestCsvImportView as HarvestCsv, TestSaveView as HarvestForm, harvest_fixtures, harvest_plan, open_item,
)


SAVE = '/api/prelievi/save/'


def test_operation_and_history_roll_back_together(writer_client, harvest_fixtures, settings, monkeypatch):
    body = HarvestForm()._base_payload(harvest_fixtures)
    pk = submit(writer_client, SAVE, **body)['row_id']
    first, second = harvest_fixtures['tractors'][:2]
    body.update({'row_id': pk, 'version': 1, 'nonce': 'retry-after-failure',
                 f'tr_{first.pk}': '0', f'tr_{second.pk}': '100'})
    before = read_log(writer_client)
    write = views._write_junctions

    def fail_after_replacement(*args):
        write(*args)
        assert Harvest.history.filter(id=pk).count() == 2
        raise RuntimeError('allocation failed')

    with monkeypatch.context() as patch:
        patch.setattr(views, '_write_junctions', fail_after_replacement)
        with pytest.raises(RuntimeError, match='allocation failed'):
            submit(writer_client, SAVE, **body)
    assert Harvest.history.filter(id=pk).count() == 1
    assert HarvestTractor.objects.get(harvest_id=pk).tractor == first
    assert read_log(writer_client) == before
    for _ in range(2):
        submit(writer_client, SAVE, **body)
    [edit] = changes(writer_client, before, settings, table=S.TABLE_HARVEST)
    assert f'{first}: 100%' in edit[S.COL_OLD_VALUE]
    assert f'{second}: 100%' in edit[S.COL_NEW_VALUE]


def test_harvest_csv_freezes_allocations_once(writer_client, harvest_fixtures, settings):
    form = HarvestCsv()
    body = {'file': form._csv_b64(form._csv_text(harvest_fixtures)), 'nonce': 'harvest-csv'}
    before = read_log(writer_client)
    for _ in range(2):
        assert form._post(writer_client, body).status_code == 200
    [row] = changes(writer_client, before, settings, table=S.TABLE_HARVEST)
    assert row[S.COL_ACTION] == S.AUDIT_INSERT
    for kind in ('species', 'tractors'):
        assert f"{harvest_fixtures[kind][0]}: 100%" in row[S.COL_NEW_VALUE]


def test_plan_date_and_transition_are_both_recorded(writer_client, planned_item, settings):
    before = read_log(writer_client)
    submit(writer_client, '/api/piano-di-taglio/transition/save/',
           harvest_plan_item_id=planned_item.pk, open=True, date='2024-09-01', note='Permit 42')
    events = changes(writer_client, before, settings)
    [plan_edit] = [event for event in events if event[S.COL_TABLE] == S.TABLE_HARVEST_PLAN_ITEM]
    assert f'{S.AUDIT_DATE_ACTUAL}: 2024-09-01' in plan_edit[S.COL_NEW_VALUE]
    assert S.AUDIT_DATE_ACTUAL not in plan_edit[S.COL_OLD_VALUE]
    [opening] = [event for event in events if event[S.COL_TABLE] == S.TABLE_HARVEST_TRANSITION]
    assert '2024-09-01' in opening[S.COL_NEW_VALUE] and 'Permit 42' in opening[S.COL_NEW_VALUE]


@pytest.mark.parametrize('kind', ['tractors', 'species'])
@pytest.mark.parametrize('legacy', [True, False])
def test_harvest_shares(writer_client, harvest_fixtures, kind, legacy, settings):
    f = harvest_fixtures
    f['species'][1].density = f['species'][0].density
    f['species'][1].save()
    a, b = f[kind][:2]
    prefix = 'sp' if kind == 'species' else 'tr'
    body = HarvestForm()._base_payload(f)
    before = read_log(writer_client)
    pk = submit(writer_client, SAVE, **body)['row_id']
    [created] = changes(writer_client, before, settings, table=S.TABLE_HARVEST)
    assert f'{a}: 100%' in created[S.COL_NEW_VALUE]
    if legacy:
        Harvest.history.filter(id=pk).update(audit_context=None)
        # Simulate a newly migrated installation.
        from apps.base.digests import mark_stale
        mark_stale('audit')
    before = read_log(writer_client)
    body.update({f'{prefix}_{a.pk}': '0', f'{prefix}_{b.pk}': '100'})
    submit(writer_client, SAVE, **body, row_id=pk, version=1)
    [edit] = changes(writer_client, before, settings, table=S.TABLE_HARVEST)
    assert f'{a}: 100%' in edit[S.COL_OLD_VALUE]
    assert f'{b}: 100%' in edit[S.COL_NEW_VALUE]
    assert edit[S.COL_ACTION] == S.AUDIT_UPDATE
    before = read_log(writer_client)
    submit(writer_client, SAVE, **body, row_id=pk, version=2)
    assert read_log(writer_client) == before
    submit(writer_client, '/api/prelievi/delete/', row_id=pk, version=3)
    [deleted] = changes(writer_client, before, settings, table=S.TABLE_HARVEST)
    assert f'{b}: 100%' in deleted[S.COL_OLD_VALUE]
    if kind == 'species':
        b.common_name = 'Renamed'
    else:
        b.name = 'Renamed'
    b.save()
    rebuilt = audit(settings)
    assert edit in rebuilt and deleted in rebuilt


def test_coppice_rotation_is_plan_and_parcel_specific(writer_client, plan, regions, eclasses, settings):
    parcel = Parcel.objects.create(
        name='cop-1', region=regions[0], eclass=next(e for e in eclasses if e.coppice),
        area_ha='3.00', intervention_interval=18, standards_per_ha=75,
    )
    for rotation in (18, 20, 20):
        before = read_log(writer_client)
        old = ParcelPlanDetail.objects.first()
        content = (
            'Anno,Compresa,Particella,Superficie intervento (ha),Turno (a),Note\r\n'
            f'2028,{parcel.region.name},{parcel.name},2.5,{rotation},Cont.\r\n'
        )
        response = _post_plan_csv_import(writer_client, harvest_plan_id=plan.pk, ceduo_file=content)
        assert response.status_code == 200, response.content[:256]
        detail = ParcelPlanDetail.objects.get(harvest_plan=plan, parcel=parcel)
        assert detail.harvest_detail.interval == rotation
        if old and old.harvest_detail_id == detail.harvest_detail_id:
            assert read_log(writer_client) == before
            continue
        [event] = changes(writer_client, before, settings, table=S.TABLE_PARCEL_PLAN_DETAIL)
        assert plan.name in event[S.COL_NEW_VALUE] and parcel.name in event[S.COL_NEW_VALUE]
        assert f'{S.COL_PERIOD_Y}: {rotation}' in event[S.COL_NEW_VALUE]
        if old:
            assert f'{S.COL_PERIOD_Y}: 18' in event[S.COL_OLD_VALUE]
