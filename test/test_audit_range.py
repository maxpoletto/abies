"""Reference resolution for Controllo."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.base import digests
from apps.base.models import HarvestPlanItem
from apps.prelievi.models import Harvest
from test.test_piano_di_taglio_views import plan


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
