"""Tree additions stay quiet. Edits and removals leave one frozen operation."""
import pytest
from simple_history.manager import HistoryManager

from apps.base.models import Sample, Survey, Tree, TreeMark, TreeSample, UsedNonce
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_audit_ordering import audit
from test.test_bosco_views import _pai_row, _preview_pai_delete
from test.test_campionamenti_views import TestTreeCsvImport as SampleCSV, sample_setup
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
    rows = writer_client.get(f"/api/controllo/details/{deleted['row_id']}/").json()['rows']
    assert S.MARK_UNNUMBERED in rows[0][1] and f'#{mark.pk}' in rows[0][1]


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


def test_structured_tree_update_and_single_delete(writer_client, sample_setup, settings):
    survey = sample_setup['survey']
    before = read_log(writer_client)
    body = dict(survey_id=survey.pk, sample_area_id=sample_setup['area'].pk,
                species_id=sample_setup['tree'].species_id, number=42, d_cm=30,
                h_m='20.5', h_measured=True, highforest=True, lat='0.001', lon='0.001')
    endpoint = '/api/campionamenti/tree/save/'
    pk = submit(writer_client, endpoint, **body)['row_id']
    assert read_log(writer_client)[1] == before[1]
    before = read_log(writer_client)
    submit(writer_client, endpoint, **{**body, 'row_id': pk, 'version': 1, 'd_cm': 32})
    [edit] = changes(writer_client, before, settings)
    assert '30' in edit[S.COL_OLD_VALUE] and '32' in edit[S.COL_NEW_VALUE]
    assert survey.name in edit[S.COL_NEW_VALUE]
    before = read_log(writer_client)
    ts = TreeSample.objects.get(pk=pk)
    submit(writer_client, f'/api/campionamenti/tree/delete/{pk}/', version=ts.version)
    assert not TreeSample.objects.filter(pk=pk).exists()
    assert Tree.objects.filter(pk=ts.tree_id).exists() and Sample.objects.filter(pk=ts.sample_id).exists()
    [deleted] = changes(writer_client, before, settings)
    assert deleted[S.COL_ACTION] == S.AUDIT_DELETE and deleted[S.COL_NEW_VALUE] == ''
    assert '42' in deleted[S.COL_OLD_VALUE] and '2024-09-15' in deleted[S.COL_OLD_VALUE]
    [detail] = survey.history.first().sample_changes
    assert detail['before']['sample_id'] == ts.sample_id
    assert detail['before']['area_id'] == sample_setup['area'].pk


def test_pai_edit_and_delete_include_all_surveys(writer_client, parcels, species, planned_item, settings):
    tree = Tree.objects.create(species=species[0])
    prior = _pai_row(tree, parcels[0], number=3, sample_date='2023-10-11')
    current = _pai_row(tree, parcels[0], number=3)
    before = read_log(writer_client)
    submit(writer_client, '/api/bosco/pai/save/', row_id=current.pk, version=1, number=3,
           species_id=species[1].pk, parcel_id=parcels[0].pk, date='2024-09-15', d_cm=42,
           h_m='18,50', lat='38,1', lon='16,1', note='Sentiero')
    assert TreeSample.objects.get(pk=prior.pk).tree.species == species[1]
    [edited] = changes(writer_client, before, settings)
    assert prior.sample.survey.name in edited[S.COL_NEW_VALUE]
    assert species[0].common_name in edited[S.COL_OLD_VALUE]
    assert species[1].common_name in edited[S.COL_NEW_VALUE]
    current.refresh_from_db()
    shared = _create_mark(planned_item, species[0])
    also = _pai_row(shared.tree, parcels[0], number=6)
    prior.preserved_number = None
    prior.save()
    before = read_log(writer_client)
    body, _ = _preview_pai_delete(writer_client, current, also)
    assert read_log(writer_client) == before
    submit(writer_client, '/api/bosco/pai/delete/', **body)
    assert not TreeSample.objects.exists() and not Tree.objects.filter(pk=tree.pk).exists()
    assert Tree.objects.filter(pk=shared.tree_id).exists()
    [deleted] = changes(writer_client, before, settings)
    assert deleted[S.COL_ACTION] == S.AUDIT_DELETE and 'PAI' in deleted[S.COL_TABLE]
    assert '2023-10-11' in deleted[S.COL_OLD_VALUE]
    history = parcels[0].region.history.first()
    assert {d['row_id'] for d in history.sample_changes} == {prior.pk, current.pk, also.pk}
    assert history.audit_context['trees']['deleted_trees'] == [tree.pk]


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


def test_csv_measurements_and_cascading_survey_delete(writer_client, parcels, species, settings):
    survey = Survey.objects.create(name='CSV target')
    parcel = parcels[0]
    content = (
        'Compresa,Particella,Albero,Pollone,Matricina,D_cm,H_m,L10_mm,Pressler,'
        'Genere,Fustaia,Data,H_measured,Lat,Lon\n'
        f'{parcel.region.name},{parcel.name},1,0,false,30,20.5,10,2,'
        f'{species[0].common_name},true,2024-09-15,true,38.5,16.1\n'
    )
    before = read_log(writer_client)
    assert SampleCSV._post(writer_client, survey.pk, content).json()['n_trees'] == 1
    [imported] = changes(writer_client, before, settings)
    assert imported[S.COL_TABLE] == S.AUDIT_SAMPLE_MEASUREMENTS
    assert '1' in imported[S.COL_NEW_VALUE] and '20,5' not in imported[S.COL_NEW_VALUE]
    empty = Sample.objects.create(survey=survey, date='2022-01-01')
    before = read_log(writer_client)
    submit(writer_client, f'/api/campionamenti/survey/delete/{survey.pk}/', version=survey.version)
    [deleted] = changes(writer_client, before, settings)
    assert deleted[S.COL_ACTION] == S.AUDIT_DELETE and deleted[S.COL_TABLE] == S.TABLE_SURVEY
    assert survey.name in deleted[S.COL_OLD_VALUE]
    assert species[0].common_name in deleted[S.COL_OLD_VALUE] and '2024-09-15' in deleted[S.COL_OLD_VALUE]
    assert not TreeSample.objects.exists()
    history = survey.history.first()
    assert empty.pk in [s['id'] for s in history.audit_context['trees']['visits']]
    rows = writer_client.get(f"/api/controllo/details/{deleted['row_id']}/").json()['rows']
    assert len(rows) == 3
    assert any('2022-01-01' in row[1] for row in rows)
