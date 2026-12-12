"""Checkbox selection stays independent of row navigation in operational tables."""
import json
import os
import subprocess
from datetime import date
from pathlib import Path

import pytest
from django.test import Client

from test.test_cartography_browser import live_server  # noqa: F401


@pytest.mark.skipif(not os.environ.get('ABIES_PLAYWRIGHT_MODULE'), reason='requires Playwright and Chromium')
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('width', [1600, 390])
def test_operational_table_workflows(live_server, client, writer_user, reader_user, parcels,
                                     crews, products, settings, width):
    from apps.base.models import HarvestPlan, HarvestPlanItem, MapFeature
    from apps.prelievi.models import Harvest

    parcels[1].name = '22'
    parcels[1].save()
    MapFeature.objects.create(parcel=parcels[0], members={'type': 'Feature'}, geometry={
        'type': 'Polygon', 'coordinates': [[[16.3, 38.6], [16.31, 38.6],
            [16.31, 38.61], [16.3, 38.61], [16.3, 38.6]]],
    })
    MapFeature.objects.create(parcel=parcels[1], members={'type': 'Feature'}, geometry={
        'type': 'Polygon', 'coordinates': [[[16.31, 38.6], [16.32, 38.6],
            [16.32, 38.61], [16.31, 38.61], [16.31, 38.6]]],
    })
    from apps.bosco import locators
    locators.refresh({})
    plan = HarvestPlan.objects.create(name='Selection plan', year_start=2026, year_end=2060)
    other = HarvestPlan.objects.create(name='Other plan', year_start=2025, year_end=2025)
    HarvestPlanItem.objects.create(harvest_plan=other, parcel=parcels[0], year_planned=2025)
    items = [HarvestPlanItem.objects.create(harvest_plan=plan, parcel=parcels[0],
             year_planned=2026 + i, volume_planned_m3=10) for i in range(32)]
    harvests = [Harvest.objects.create(parcel=parcels[0], crew=crews[0], product=products[0],
                date=date(2026, 12, i + 1), mass_q=10) for i in range(3)]
    reader_client = Client()
    reader_client.force_login(reader_user)
    reader_session = reader_client.cookies[settings.SESSION_COOKIE_NAME].value
    client.force_login(writer_user)
    result = subprocess.run(['node', str(Path(__file__).with_name('js') / 'table-workflows.cjs')],
        env={**os.environ, 'TEST_URL':live_server.url, 'TEST_WIDTH':str(width),
             'TEST_PLAN':str(plan.pk), 'TEST_OTHER_PLAN':str(other.pk),
             'TEST_REGION':str(parcels[0].region_id), 'TEST_PARCEL':str(parcels[0].pk),
             'TEST_OTHER_PARCEL':str(parcels[1].pk),
             'TEST_ITEMS':json.dumps([item.pk for item in items]),
             'TEST_HARVESTS':json.dumps([harvest.pk for harvest in harvests]),
             'TEST_READER_SESSION':reader_session,
             'TEST_SESSION':client.cookies[settings.SESSION_COOKIE_NAME].value},
        capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
