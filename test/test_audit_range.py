"""Audit reference resolution and on-demand tree details."""
import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.base import digests, tree_history
from apps.base.models import HarvestPlanItem, Survey
from apps.prelievi.models import Harvest
from config import strings as S
from test.audit import read_log, submit
from test.test_mark_bulk_edit import marks, payload
from test.test_piano_di_taglio_views import plan, reader_client, writer_client


def test_reference_query_count_is_independent_of_number_of_interventions(plan, parcels, crews, products):
    for index in range(100):
        item = HarvestPlanItem.objects.create(harvest_plan=plan, parcel=parcels[0],
                                             year_planned=2026, note=f'Worksite {index}')
        Harvest.objects.create(harvest_plan_item=item, parcel=parcels[0], date='2026-07-01',
                               crew=crews[0], product=products[0], mass_q=10, volume_m3=1)
    models = len(digests._audit_configs())
    with CaptureQueriesContext(connection) as queries:
        digests.generate_audit()
    assert len(queries) == models
    for cls in [HarvestPlanItem, Harvest]:
        cls.history.update(audit_context=None)
    with CaptureQueriesContext(connection) as queries:
        digests.generate_audit()
    assert len(queries) <= models + 10


@pytest.mark.parametrize('legacy', [True, False])
def test_large_correction_breakdown_only_downloaded_on_demand(writer_user, reader_client, marks, legacy):
    item = marks[0].harvest_plan_item
    changes = [{'row_id': i, 'number': i, 'before': {'operator': f'Original {i}'},
                'after': {'operator': 'Corrected'}} for i in range(1, 5001)]
    if legacy:
        item.history.bulk_history_create([item], update=True, custom_historical_attrs={'mark_changes': changes})
    else:
        tree_history.record(item, writer_user, changes)
    identity = f'base.harvestplanitem:{item.history.first().pk}'
    _, served = read_log(reader_client)
    event = served[identity]
    assert event['audit_details']
    assert '5000' in event[S.COL_OLD_VALUE] and 'Original' not in str(event)
    assert len(str(event)) < 1000
    url = f'/api/controllo/details/{identity}/'
    assert Client().get(url).status_code == 302
    result = reader_client.get(url)
    assert result.status_code == 200 and 'no-store' in result['Cache-Control']
    rows = result.json()['rows']
    assert len(rows) == 5000
    assert 'Original 5000' in rows[-1][1] and 'Corrected' in rows[-1][2]
    assert marks[0].pk == changes[0]['row_id']


def test_batch_details_can_be_retrieved_after_subject_deletion(writer_client, reader_client, marks):
    submit(writer_client, '/api/piano-di-taglio/mark/bulk-edit/', **payload(marks, {'operator': 'Fixed'}))
    history = marks[0].harvest_plan_item.history.first()
    identity = f'base.harvestplanitem:{history.pk}'
    _, served = read_log(reader_client)
    assert served[identity]['audit_details']
    for row in marks:
        row.delete()
    HarvestPlanItem.objects.filter(pk=marks[0].harvest_plan_item_id).delete()
    response = reader_client.get(f'/api/controllo/details/{identity}/')
    assert response.status_code == 200
    assert len(response.json()['rows']) == 3
    assert 'Alice' in response.json()['rows'][0][1]


@pytest.mark.parametrize('identity', ['unknown:1', 'base.user:1', 'base.crew:1', 'base.region:1',
                                      'base.survey:1', 'base.survey:bogus', 'base.survey:' + '9' * 30])
def test_only_tree_history_can_be_loaded(reader_client, identity):
    Survey.objects.create(name='Ordinary survey metadata')
    assert reader_client.get(f'/api/controllo/details/{identity}/').status_code == 404
