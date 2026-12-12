"""Small region locators depend only on published parcel geometry."""
import gzip
import json

import pytest
from django.urls import reverse
from shapely.geometry import LineString, box, mapping

from apps.base.models import MapDrawing, MapFeature, RoadType
from apps.bosco import locators


@pytest.fixture
def outlines(parcels):
    return [MapFeature.objects.create(parcel=parcel, members={'type': 'Feature'},
            geometry=mapping(box(16 + i * .01, 38, 16.01 + i * .01, 38.01)))
            for i, parcel in enumerate(parcels[:2])]


def load(region_id):
    with gzip.open(locators.path(region_id), 'rt') as stream:
        return json.load(stream)


@pytest.mark.django_db
def test_locator_generation_and_conditional_serving(client, reader_user, parcels, outlines):
    region_id = parcels[0].region_id
    url = reverse('bosco-map-locator', args=[region_id])
    assert client.get(url).status_code == 302
    client.force_login(reader_user)
    empty = client.get(url)
    assert empty.status_code == 200
    assert empty.json()['parcels'] == []
    assert not locators.path(region_id).exists(), 'GET never performs cartographic processing'
    known = {}
    locators.refresh(known)
    data = load(region_id)
    assert [parcel['id'] for parcel in data['parcels']] == [p.pk for p in parcels[:2]]
    assert data['view_box'] == [0, 0, 120, 72]
    response = client.get(url, headers={'If-None-Match': empty['ETag']})
    assert response.status_code == 200
    assert json.loads(gzip.decompress(response.getvalue())) == data
    assert 'no-store' in response['Cache-Control']
    assert client.get(url, headers={'If-None-Match': response['ETag']}).status_code == 304
    assert client.get(reverse('bosco-map-locator', args=[999999])).status_code == 404


@pytest.mark.django_db
def test_geometry_updates_reframe_whole_region_but_other_edits_do_not(parcels, outlines):
    region = parcels[0].region
    known = {}
    locators.refresh(known)
    dest = locators.path(region.pk)
    initial = dest.read_bytes()
    before = load(region.pk)
    parcels[0].name = 'Renamed'
    parcels[0].save()
    outlines[0].members = {'type': 'Feature', 'properties': {'name': 'Renamed'}}
    outlines[0].version += 1
    outlines[0].save()
    MapDrawing.objects.create(region=region, name='Drawing', parts=[])
    road = MapFeature.objects.create(region=region, road_type=RoadType.objects.create(name='Locator road', sort_order=100),
        name='Road', geometry=mapping(LineString([(0, 0), (1, 1)])), members={'type': 'Feature'})
    locators.refresh(known)
    assert dest.read_bytes() == initial
    road.delete()
    outlines[0].geometry = mapping(box(15.9, 38, 16.01, 38.01))
    outlines[0].version += 1
    outlines[0].save()
    locators.refresh(known)
    after = load(region.pk)
    assert all(old['path'] != new['path'] for old, new in zip(before['parcels'], after['parcels']))
    outlines[0].delete()
    locators.refresh(known)
    assert [p['id'] for p in load(region.pk)['parcels']] == [parcels[1].pk]
    outlines[1].published = False
    outlines[1].save()
    locators.refresh(known)
    assert load(region.pk)['parcels'] == []


@pytest.mark.django_db
def test_missing_files_recover_and_unchanged_regions_skip_geometry_reads(parcels, outlines, monkeypatch):
    known = {}
    locators.refresh(known)
    build = locators.build
    calls = []
    monkeypatch.setattr(locators, 'build', lambda rows: calls.append(rows) or build(rows))
    locators.refresh(known)
    assert calls == []
    locators.path(parcels[0].region_id).unlink()
    locators.refresh(known)
    assert len(calls) == 1
    assert load(parcels[0].region_id)['parcels']
    locators.path(parcels[0].region_id).write_bytes(b'corrupt cached data')
    locators.refresh(known)
    assert len(calls) == 2
    assert load(parcels[0].region_id)['parcels']


def test_locator_preserves_holes_and_detached_polygons():
    from shapely.geometry import MultiPolygon, Polygon
    polygon = Polygon([(0, 55), (.1, 55), (.1, 55.1), (0, 55.1)],
                      holes=[[(.02, 55.02), (.08, 55.02), (.08, 55.08), (.02, 55.08)]])
    data = locators.build([(10, mapping(MultiPolygon([polygon, box(.2, 55, .22, 55.02)])))])
    assert data['parcels'][0]['path'].count('M') == 3
    assert data['parcels'][0]['path'].count('Z') == 3
    assert locators.build([])['parcels'] == []


@pytest.mark.django_db
def test_failed_publication_retains_complete_previous_file_and_retries(parcels, outlines, monkeypatch):
    known = {}
    locators.refresh(known)
    region_id = parcels[0].region_id
    before = locators.path(region_id).read_bytes()
    outlines[0].geometry = mapping(box(15.9, 38, 16.01, 38.01))
    outlines[0].version += 1
    outlines[0].save()
    write = locators._write_gzip_json
    def fail(*_):
        raise OSError('Storage unavailable')
    monkeypatch.setattr(locators, '_write_gzip_json', fail)
    locators.refresh(known)
    assert locators.path(region_id).read_bytes() == before
    monkeypatch.setattr(locators, '_write_gzip_json', write)
    locators.refresh(known)
    assert locators.path(region_id).read_bytes() != before


@pytest.mark.django_db
def test_imported_geometry_is_prepared_in_the_existing_worker(parcels, tmp_path, monkeypatch):
    from django.core.management import call_command
    from apps.base.map_data import import_parcel_map
    from apps.bosco.management.commands import run_terrain_worker as worker
    parcel = parcels[0]
    source = tmp_path / 'map.geojson'
    source.write_text(json.dumps({'type':'FeatureCollection','features':[{
        'type':'Feature','properties':{'layer':parcel.region.name,'name':f'{parcel.region.name}-{parcel.name}'},
        'geometry':mapping(box(16,38,16.01,38.01)),
    }]}))
    import_parcel_map(source)
    assert not locators.path(parcel.region_id).exists()
    monkeypatch.setattr(worker.terrain_queue, 'claim', lambda: None)
    monkeypatch.setattr(worker.terrain_queue, 'schedule', lambda _: None)
    call_command('run_terrain_worker', once=True)
    assert [p['id'] for p in load(parcel.region_id)['parcels']] == [parcel.pk]


@pytest.mark.django_db
def test_locators_refresh_between_steps_of_a_long_terrain_job(parcels, outlines, monkeypatch):
    from django.core.management import call_command
    from apps.bosco.management.commands import run_terrain_worker as worker
    elapsed = [0]
    monkeypatch.setattr(worker.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(worker.terrain_queue, 'claim', lambda: object())
    monkeypatch.setattr(worker.terrain_queue, 'schedule', lambda _: None)
    def build_terrain(_job, _now, progress):
        before = load(parcels[0].region_id)
        outlines[0].geometry = mapping(box(15.9, 38, 16.01, 38.01))
        outlines[0].version += 1
        outlines[0].save()
        elapsed[0] += 3
        progress()
        assert load(parcels[0].region_id) != before
    monkeypatch.setattr(worker.satellite_refresh, 'refresh', build_terrain)
    call_command('run_terrain_worker', once=True)


def test_legacy_self_intersecting_outline_can_be_displayed_without_changing_source():
    geometry = {'type':'Polygon','coordinates':[[[16,38],[16.01,38.01],[16.01,38],[16,38.01],[16,38]]]}
    before = json.dumps(geometry)
    data = locators.build([(4,geometry)])
    assert data['parcels'][0]['id'] == 4
    assert data['parcels'][0]['path'].count('M') == 2
    assert json.dumps(geometry) == before
