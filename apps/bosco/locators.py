"""Precomputed, north-up parcel paths for Bosco's small region locators."""
import gzip
import json
import logging
from collections import defaultdict

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.cache import get_conditional_response
from django.views.decorators.http import require_GET

from apps.base.digests import _write_gzip_json
from apps.base.http import CACHE_NO_STORE, apply_cache_control, conditional_file_response
from apps.base.models import MapFeature, Region

logger = logging.getLogger(__name__)
VIEW_BOX = [0, 0, 120, 72]
EMPTY = {'view_box': VIEW_BOX, 'parcels': []}


def path(region_id):
    return settings.DIGEST_DIR / f'region_locator_{region_id}.json.gz'


def build(rows):
    from rasterio.warp import transform_geom
    from shapely import make_valid, union_all
    from shapely.affinity import affine_transform
    from shapely.geometry import shape

    by_parcel = defaultdict(list)
    for parcel_id, geometry in rows:
        polygon = shape(transform_geom('EPSG:4326', 'EPSG:3857', geometry))
        if polygon.geom_type not in ('Polygon', 'MultiPolygon'):
            raise ValueError('Map locator requires parcel polygons')
        # Legacy imported rings may cross themselves. Repair only this small
        # display representation, discarding collapsed line/point remnants.
        polygon = make_valid(polygon, method='structure', keep_collapsed=False)
        if not polygon.is_empty:
            by_parcel[parcel_id].append(polygon)
    if not by_parcel:
        return EMPTY
    polygons = {pk: union_all(parts) for pk, parts in by_parcel.items()}
    bounds = [polygon.bounds for polygon in polygons.values()]
    west, south = min(b[0] for b in bounds), min(b[1] for b in bounds)
    east, north = max(b[2] for b in bounds), max(b[3] for b in bounds)
    width, height, padding = VIEW_BOX[2], VIEW_BOX[3], 4
    scale = min((width - 2 * padding) / (east - west), (height - 2 * padding) / (north - south))
    transform = [scale, 0, 0, -scale,
                 width / 2 - scale * (west + east) / 2,
                 height / 2 + scale * (south + north) / 2]
    parcels = []
    for parcel_id, polygon in sorted(polygons.items()):
        # Subpixel simplification bounds download size without losing topology.
        polygon = affine_transform(polygon, transform).simplify(.2, preserve_topology=True)
        parts = [polygon] if polygon.geom_type == 'Polygon' else polygon.geoms
        rings = [ring for part in parts for ring in [part.exterior, *part.interiors]]
        commands = ['M' + 'L'.join(f'{x:.1f},{y:.1f}' for x, y, *_ in list(ring.coords)[:-1]) + 'Z'
                    for ring in rings]
        parcels.append({'id': parcel_id, 'path': ''.join(commands)})
    return {'view_box': VIEW_BOX, 'parcels': parcels}


def _file_stamp(dest):
    try:
        stat = dest.stat()
        return stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    except FileNotFoundError:
        return None


def refresh(known):
    """Run in the geographic worker; unchanged regions require no geometry reads.

    Version/identity checks are cheap wake-up hints, not product dependencies.
    Only changed rendered parcel geometry replaces an existing publication.
    """
    regions = set(Region.objects.values_list('pk', flat=True))
    tokens = defaultdict(list)
    for pk, version, parcel_id, region_id in MapFeature.objects.filter(
        published=True, road_type__isnull=True, parcel__isnull=False,
    ).order_by('pk').values_list('pk', 'version', 'parcel_id', 'parcel__region_id'):
        tokens[region_id].append((pk, version, parcel_id))
    for region_id in regions:
        dest = path(region_id)
        token = tuple(tokens[region_id])
        if known.get(region_id) == (token, _file_stamp(dest)):
            continue
        try:
            rows = MapFeature.objects.filter(published=True, parcel__region_id=region_id,
                road_type__isnull=True).order_by('pk').values_list('parcel_id', 'geometry')
            data = build(rows)
            try:
                with gzip.open(dest, 'rt') as source:
                    previous = json.load(source)
            except (OSError, ValueError):
                previous = None
            if data != previous:
                _write_gzip_json(data, dest)
            known[region_id] = token, _file_stamp(dest)
        except (OSError, ValueError):
            logger.exception('Could not refresh map locators for region %s', region_id)
    for region_id in set(known) - regions:
        path(region_id).unlink(missing_ok=True)
        del known[region_id]


@login_required
@require_GET
def data(request, region_id):
    get_object_or_404(Region.objects.only('pk'), pk=region_id)
    try:
        return conditional_file_response(request, path(region_id), content_type='application/json',
            content_encoding='gzip', cache_control=CACHE_NO_STORE, use_etag=True)
    except FileNotFoundError:
        # A fresh instance can be viewed before the worker's first pass.
        response = JsonResponse(EMPTY)
        response['ETag'] = '"map-locator-empty-v1"'
        apply_cache_control(response, CACHE_NO_STORE)
        return get_conditional_response(request, etag=response['ETag'], response=response)
