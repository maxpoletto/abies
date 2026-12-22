"""Tree additions stay quiet. Edits and removals leave one frozen operation."""
import pytest
from simple_history.manager import HistoryManager

from apps.base.models import Tree, TreeMark, UsedNonce
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_audit_ordering import audit
from test.test_piano_di_taglio_views import (
    TestMarkCSVImport as MarkCSV, TestMarkSave as MarkForm, _create_mark,
    plan, planned_item, writer_client,
)


def test_mark_edit_renumber_then_batch_delete(writer_client, writer_user, planned_item, species, settings):
    form = MarkForm()
    body = form._mark_body(planned_item, species[0])
    body.pop('nonce')
    before = read_log(writer_client)
    first = submit(writer_client, form.SAVE_URL, **body, number=42)['row_id']
    count = planned_item.history.count()
    second = submit(writer_client, form.SAVE_URL, **body, number=44)['row_id']
    assert planned_item.history.count() == count, 'A later addition changes only the marked total'
    [transition] = changes(writer_client, before, settings)
    assert transition[S.COL_TABLE] == S.TABLE_HARVEST_PLAN_ITEM

    before = read_log(writer_client)
    submit(writer_client, form.SAVE_URL, **{**body, 'row_id': first, 'version': 1,
           'operator': 'Piero', 'number': 43, 'species_id': species[1].pk})
    [edit] = changes(writer_client, before, settings)
    assert edit[S.COL_ACTION] == S.AUDIT_UPDATE and edit[S.COL_USER] == writer_user.username
    assert '42' in edit[S.COL_OLD_VALUE] and '43' in edit[S.COL_NEW_VALUE]
    assert 'Mario' in edit[S.COL_OLD_VALUE] and 'Piero' in edit[S.COL_NEW_VALUE]
    assert species[0].common_name in edit[S.COL_OLD_VALUE]
    assert species[1].common_name in edit[S.COL_NEW_VALUE]
    before = read_log(writer_client)
    request = dict(harvest_plan_item_id=planned_item.pk, nonce='multi-delete',
                   rows=[{'row_id': first, 'version': 2}, {'row_id': second, 'version': 1}])
    result = submit(writer_client, form.DELETE_URL, **request)
    assert submit(writer_client, form.DELETE_URL, **request) == result
    assert not TreeMark.objects.exists() and not Tree.objects.exists()
    [deletion] = changes(writer_client, before, settings)
    assert deletion[S.COL_ACTION] == S.AUDIT_DELETE and deletion[S.COL_NEW_VALUE] == ''
    assert deletion[S.COL_TABLE] == S.AUDIT_MARK_METADATA
    assert deletion[S.COL_USER] == writer_user.username
    assert '43' in deletion[S.COL_OLD_VALUE] and '44' in deletion[S.COL_OLD_VALUE]
    assert {r['row_id'] for r in planned_item.history.first().mark_changes} == {first, second}
    species[1].common_name = 'New name'
    species[1].save()
    assert edit in audit(settings) and deletion in audit(settings)


def test_unnumbered_zero_volume_mark_still_audited(writer_client, planned_item, species, settings):
    mark = _create_mark(planned_item, species[0])
    mark.number = None
    mark.save()
    assert mark.volume_m3 is None
    before = read_log(writer_client)
    submit(writer_client, MarkForm.DELETE_URL, row_id=mark.pk, version=mark.version)
    [deleted] = changes(writer_client, before, settings)
    assert S.MARK_UNNUMBERED in deleted[S.COL_OLD_VALUE]
    assert mark.operator in deleted[S.COL_OLD_VALUE]
    [detail] = planned_item.history.first().mark_changes
    assert detail['row_id'] == mark.pk and detail['before']['tree_id'] == mark.tree_id


@pytest.mark.parametrize('nonce', ['', 'delete-me'])
def test_audit_failure_rolls_back_deleted_marks_and_totals(
        writer_client, planned_item, species, monkeypatch, nonce):
    mark = _create_mark(planned_item, species[0])
    before = read_log(writer_client)

    def fail(*args, **kwargs):
        raise RuntimeError('Missing history')

    monkeypatch.setattr(HistoryManager, 'bulk_history_create', fail)
    fields = {'row_id': mark.pk, 'version': mark.version}
    if nonce:
        fields['nonce'] = nonce
    with pytest.raises(RuntimeError, match='Missing history'):
        writer_client.post(MarkForm.DELETE_URL, fields, content_type='application/json')
    assert TreeMark.objects.filter(pk=mark.pk).exists()
    assert Tree.objects.filter(pk=mark.tree_id).exists()
    assert not UsedNonce.objects.filter(nonce=nonce).exists()
    assert read_log(writer_client) == before


def test_csv_mark_import_summarizes_only_new_marks(writer_client, planned_item, species, parcels, settings):
    parcel = parcels[0]
    content = MarkCSV._csv_content([
        ['01/06/2025', parcel.region.name, parcel.name, '0', number, species[0].common_name,
         30, '20,0', '0', '38.5', '16.3', 5, 'Mario'] for number in [42, 43]
    ])
    before = read_log(writer_client)
    assert MarkCSV._post(writer_client, planned_item, content).json()['imported'] == 2
    [imported] = changes(writer_client, before, settings, table=S.AUDIT_MARK_METADATA)
    assert '2' in imported[S.COL_NEW_VALUE] and 'Mario' not in imported[S.COL_NEW_VALUE]
    before = read_log(writer_client)
    assert MarkCSV._post(writer_client, planned_item, content).json()['imported'] == 0
    assert read_log(writer_client)[1] == before[1]
