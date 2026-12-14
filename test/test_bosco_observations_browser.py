"""Bosco sidebar, observation selection and map/list synchronization in Chromium."""
import os
from pathlib import Path
import subprocess

import pytest

from test.test_bosco_views import _pai_row
from test.test_cartography_browser import live_server, road_editor_data  # noqa: F401


@pytest.mark.skipif(not os.environ.get('ABIES_PLAYWRIGHT_MODULE'), reason='requires Playwright and Chromium')
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('width,reader', [(1280, False), (390, False), (1280, True)])
def test_observation_list(live_server, client, writer_user, reader_user, road_editor_data,
                          species, settings, width, reader):
    from apps.base.models import Observation, ObservationCategory, Tree

    parcel, _, _ = road_editor_data
    fir = Tree.objects.create(species=species[0])
    _pai_row(fir, parcel, number=11, sample_date='2022-09-15')
    _pai_row(fir, parcel, number=11, lat=38.005, lon=16.006, note='Sentiero')
    _pai_row(Tree.objects.create(species=species[1]), parcel, number=2, lat=38.005, lon=16.004)
    _pai_row(Tree.objects.create(species=species[1]), parcel, number=8, lat=None, lon=None,
             h_m=None, h_measured=False, note='Storico')
    category = ObservationCategory.objects.create(name='Prova')
    for name, date in [('Frana', '2025-12-31'), ('Vento', '2026-02-01'), ('Ramo', '2026-03-01')]:
        obs = Observation.objects.create(region=parcel.region, date=date, operator='Luca',
                                         text=name, lat=38.005, lon=16.002 if name == 'Frana' else 16.008)
        obs.categories.add(category)
    client.force_login(reader_user if reader else writer_user)
    result = subprocess.run(['node', str(Path(__file__).with_name('js') / 'bosco-observations.cjs')],
        env={**os.environ, 'TEST_URL': live_server.url, 'TEST_WIDTH': str(width),
             'TEST_REGION': str(parcel.region_id), 'TEST_READER': str(int(reader)),
             'TEST_SESSION': client.cookies[settings.SESSION_COOKIE_NAME].value},
        capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert Tree.objects.filter(pk=fir.pk).exists() == reader
    assert not Observation.objects.filter(archived=True).exists()
    assert Observation.objects.count() == 3
