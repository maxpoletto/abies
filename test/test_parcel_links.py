"""Table links use explicit parcel identities, including same-named parcels."""
import gzip
import importlib
import json
from datetime import date
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection

from apps.base.models import DigestStatus, HarvestPlan, HarvestPlanItem, Sample, Survey, Tree, TreeMark, TreeSample
from config.constants import COL_PARCEL_ID, COL_REGION_ID, FIELD_REGION_ID


@pytest.mark.django_db
@pytest.mark.parametrize('kind', ['survey', 'mark', 'plan'])
def test_parcel_identities_in_table_digests(client, reader_user, parcels, species, kind):
    first, _, second = parcels
    assert first.name == second.name and first.region_id != second.region_id
    client.force_login(reader_user)
    plan = HarvestPlan.objects.create(name='Parcel links', year_start=2026, year_end=2027)
    survey = Survey.objects.create(name='Parcel links')
    sample = Sample.objects.create(survey=survey, date=date(2026,12,1))
    records = []
    for number, parcel in enumerate([first,second],1):
        item = HarvestPlanItem.objects.create(harvest_plan=plan, parcel=parcel, year_planned=2026)
        values = dict(tree=Tree.objects.create(species=species[0]), parcel=parcel,
                      number=number, d_cm=30, h_m=20)
        if kind == 'survey':
            row = TreeSample.objects.create(sample=sample, **values)
            url = f'/api/campionamenti/trees/{survey.pk}/'
        elif kind == 'mark':
            row = TreeMark.objects.create(harvest_plan_item=item, date=date(2026,12,1), **values)
            url = f'/api/piano-di-taglio/mark-trees/{item.pk}/'
        else:
            row = item
            url = '/api/piano-di-taglio/items/data/'
        records.append((row.pk,parcel,url))
    for row_id, parcel, url in records:
        response = client.get(url)
        assert response.status_code == 200
        payload = json.loads(gzip.decompress(response.getvalue()))
        row = next(row for row in payload['rows'] if row[0] == row_id)
        region_column = FIELD_REGION_ID if kind == 'plan' else COL_REGION_ID
        assert row[payload['columns'].index(region_column)] == parcel.region_id
        assert row[payload['columns'].index(COL_PARCEL_ID)] == parcel.pk


@pytest.mark.django_db
def test_parcel_link_upgrade_invalidates_existing_digests():
    refresh = importlib.import_module('apps.base.migrations.0059_parcel_link_digests').refresh_parcel_links
    related = ['harvest_plan_items','sampled_trees_12','mark_trees_24']
    unrelated = ['prelievi','parcels','species']
    for name in related+unrelated:
        DigestStatus.objects.update_or_create(name=name,defaults={'stale':False,'dirty_seq':7})
    refresh(apps,SimpleNamespace(connection=connection))
    for name in related+unrelated:
        status = DigestStatus.objects.get(pk=name)
        assert (status.stale,status.dirty_seq) == ((True,8) if name in related else (False,7))


@pytest.mark.django_db
def test_parcel_link_upgrade_replaces_untracked_files(client, reader_user, parcels, settings, tmp_path):
    """Precomputed files without status rows must also acquire the new schema."""
    settings.DIGEST_DIR = tmp_path
    parcel = parcels[0]
    survey = Survey.objects.create(name='Empty survey')
    plan = HarvestPlan.objects.create(name='Links', year_start=2026, year_end=2027)
    item = HarvestPlanItem.objects.create(harvest_plan=plan, region=parcel.region, year_planned=2026)
    files = {
        'harvest_plan_items': '/api/piano-di-taglio/items/data/',
        f'sampled_trees_{survey.pk}': f'/api/campionamenti/trees/{survey.pk}/',
        f'mark_trees_{item.pk}': f'/api/piano-di-taglio/mark-trees/{item.pk}/',
    }
    for name in files:
        DigestStatus.objects.filter(pk=name).delete()
        (tmp_path / f'{name}.json.gz').write_bytes(gzip.compress(b'{"columns":[],"rows":[]}'))
    refresh = importlib.import_module('apps.base.migrations.0059_parcel_link_digests').refresh_parcel_links
    refresh(apps,SimpleNamespace(connection=connection))
    client.force_login(reader_user)
    for name, url in files.items():
        response = client.get(url)
        assert response.status_code == 200
        payload = json.loads(gzip.decompress(response.getvalue()))
        assert COL_PARCEL_ID in payload['columns']
        if name == 'harvest_plan_items':
            row = next(row for row in payload['rows'] if row[0] == item.pk)
            assert row[payload['columns'].index(COL_PARCEL_ID)] is None
            assert row[payload['columns'].index(FIELD_REGION_ID)] == parcel.region_id
        assert not DigestStatus.objects.get(pk=name).stale
