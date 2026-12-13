"""Inspect the local or mounted Abies data directory without running a refresh."""
from collections import Counter, defaultdict
import os
from pathlib import Path

import rasterio
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
from shapely.geometry import shape

from apps.base.geodesy import planar_polygon
from apps.base.http import file_content_etag
from apps.base.models import (
    MapFeature, Parcel, Region, SatelliteCredentials, SatelliteSeason, TerrainDataset,
    TerrainLayer, TerrainRefresh,
)
from apps.bosco import (
    map_context_data, satellite, satellite_grid, satellite_refresh, terrain_products,
    terrain_queue, terrain_rasters, terrain_storage,
)
from apps.bosco.satellite_credentials import load_credentials
from apps.bosco.satellite_data import PARCEL_SCHEMA_VERSION, parcel_snapshot_key
from apps.ipso.models import IpsoUpload
from apps.ipso.staging import read_staged_payload


def _size(path):
    """Logical file sizes. Never descend through links or open special files."""
    size = 0
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                size += _size(entry.path)
            elif entry.is_file(follow_symlinks=False):
                size += entry.stat(follow_symlinks=False).st_size
    return size


def _legacy_tiffs(root, revision, dates):
    counts = Counter()
    for folder in root.iterdir():
        if not satellite.DATE_DIR_RE.fullmatch(folder.name):
            continue
        if folder.is_symlink() or not folder.is_dir():
            counts['skipped'] += 1
            continue
        for old in folder.glob('*.tif'):
            current = revision / folder.name / old.name
            if (old.is_symlink() or not old.is_file() or current.parent.is_symlink()
                    or current.is_symlink()):
                counts['skipped'] += 1
            elif folder.name not in dates or not current.is_file():
                counts['unmatched'] += 1
            elif old.samefile(current):
                counts['linked'] += 1
            elif file_content_etag(old) == file_content_etag(current):
                counts['duplicates'] += 1
                counts['bytes'] += old.stat().st_size
            else:
                counts['different'] += 1
    return counts


def _print_status(region, revision):
    if not revision:
        return 'no selected revision'
    if not terrain_products.ready(revision, region.map_key):
        return 'missing or incomplete'
    root = terrain_storage.revision_path(region.map_key, revision.pk)
    try:
        context = map_context_data.read_context(root / 'print-context.json.gz')
        fingerprint, _ = map_context_data.published_region_geometry(region)
        return 'current' if map_context_data.context_matches(context, region.map_key, fingerprint) else 'stale'
    except (OSError, map_context_data.MapContextError):
        return 'unreadable'


class Command(BaseCommand):
    help = 'Inspect runtime files, staged uploads and published geographic data without making changes.'
    requires_system_checks = []

    def handle(self, **options):
        if (connection.vendor == 'sqlite' and not connection.is_in_memory_db()
                and not Path(connection.settings_dict['NAME']).is_file()):
            raise CommandError('No installed Abies database found.')
        self.stdout.write(f'Abies {settings.ABIES_INSTANCE} — {settings.DATA_DIR} (read-only)')
        self._inventory()
        migrations = MigrationRecorder(connection).applied_migrations()
        if ('base', '0035_map_features') not in migrations:
            self.stdout.write('Migration 0035 pending. Keep geo/terreni.geojson for the map import.')
            return
        if ('base', '0038_classified_map_features') not in migrations:
            self.stdout.write('Migration 0035 applied. Keep geo/terreni.geojson until map migrations finish.')
            return
        count = MapFeature.objects.filter(published=True, road_type__isnull=True).count()
        self.stdout.write(f'Migration 0035 applied, {count} published parcel features.')
        if (settings.GEO_DIR / 'terreni.geojson').is_file():
            action = 'review for archival' if count else 'keep until the map is verified'
            self.stdout.write(f'geo/terreni.geojson is a migration input — {action}.')
        if ('ipso', '0011_relative_inbox_paths') not in migrations:
            self.stdout.write('Ipso migration 0011 pending. Run migrations before checking the inbox.')
        else:
            self._inbox()
        if ('base', '0057_independent_terrain_layers') not in migrations:
            self.stdout.write('Apply terrain migrations before checking map products.')
            return
        status = 'absent'
        if SatelliteCredentials.objects.exclude(encrypted_secret='').exists():
            status = 'configured' if load_credentials() else 'unreadable'
        self.stdout.write(f'Copernicus credentials: {status} (no network test)')
        self._prepared()
        jobs = {j.region_id: j for j in TerrainRefresh.objects.select_related('terrain_revision')}
        for region in Region.objects.order_by('name'):
            job = jobs.get(region.pk)
            state = job.state if job else 'no refresh'
            if job and job.failure.get('kind'):
                state += f' ({job.failure["kind"]})'
            self.stdout.write(f'\n{region.name} [{region.map_key}] — {state}')
            for check in (self._terrain, self._satellite):
                try:
                    check(region, job)
                except OSError as error:
                    self.stdout.write(f'  Incomplete check ({error.strerror}). Keep existing files and retry.')

    def _inventory(self):
        self.stdout.write('File sizes in MiB (logical, symlinks skipped)')
        for path in sorted(settings.DATA_DIR.iterdir()):
            if path in (settings.TERRAIN_DIR, settings.GEO_DIR) and not path.is_symlink() and path.is_dir():
                for part in sorted(path.iterdir()):
                    self._entry(part)
            else:
                self._entry(path)

    def _entry(self, path):
        name = path.relative_to(settings.DATA_DIR) if path.is_relative_to(settings.DATA_DIR) else path
        try:
            if path.is_symlink():
                self.stdout.write(f'  skipped link  {name}')
            elif path.is_dir() or path.is_file():
                size = _size(path) if path.is_dir() else path.stat().st_size
                self.stdout.write(f'  {size / 2**20:10.2f}  {name}')
        except OSError:
            self.stdout.write(f'  could not finish scanning {name}')

    def _inbox(self):
        self.stdout.write('Ipso staged JSON')
        counts = defaultdict(Counter)
        for row in IpsoUpload.objects.only('state', 'session_id', 'inbox_path', 'checksum').iterator():
            group = counts[row.state]
            group['total'] += 1
            try:
                _, error = read_staged_payload(row)
                group['unreadable' if error else 'verified'] += 1
            except ValueError:
                group['invalid'] += 1
            except OSError:
                group['unreadable'] += 1
        if not counts:
            self.stdout.write('  No uploads')
        for state, group in sorted(counts.items()):
            self.stdout.write(f'  {state}: {group["total"]} total, {group["verified"]} verified, '
                              f'{group["invalid"]} invalid path, {group["unreadable"]} unreadable')

    def _prepared(self):
        # Only derive cache names. Calling prepare() or mosaic() would write files.
        active = set()
        for dataset in TerrainDataset.objects.filter(active=True).select_related('current_revision'):
            if dataset.current_revision:
                active.update(terrain_rasters.prepared_path(item) for item in dataset.current_revision.rasters)
        for manifest in TerrainLayer.objects.filter(active=True).values_list('manifest', flat=True):
            active.add(terrain_rasters.mosaic_path(manifest['sources'], manifest['layer']['bounds']))
        root = settings.TERRAIN_DIR / 'prepared'
        if root.is_symlink():
            self.stdout.write('Skipping linked terrain cache.')
            return
        other = sorted(p for p in root.glob('*.tif') if p not in active and not p.is_symlink() and p.is_file())
        self.stdout.write(f'Prepared terrain files outside active datasets and layers: {len(other)}')
        for path in other:
            self._entry(path)

    def _terrain(self, region, job):
        status = _print_status(region, job.terrain_revision if job else None)
        self.stdout.write(f'  Print context: {status}')
        flat = map_context_data.context_path(settings.MAP_CONTEXT_DIR, region.map_key)
        if flat.is_file():
            action = 'review for archival' if status == 'current' else 'keep until verified'
            self.stdout.write(f'  map-context/ standalone file: {action}')
        for layer in TerrainLayer.objects.filter(region=region, active=True).order_by('key'):
            state = 'present' if terrain_products.layer_ready(layer) else 'incomplete'
            self.stdout.write(f'  Hillshade {layer.key}: {state}')

    def _satellite(self, region, job):
        if not job or not job.revision_id:
            self.stdout.write('  No selected satellite revision. Keep any legacy imagery.')
            return
        revision = terrain_queue.revision_dir(region.map_key, job.revision_id)
        root = settings.SATELLITE_DIR / str(region.map_key)
        if any(p.is_symlink() for p in (root, revision.parent, revision, revision / 'manifest.json',
                                        revision / 'timeseries.json', revision / 'parcel-mask.tif')):
            self.stdout.write('  Skipping linked satellite data — keep legacy imagery.')
            return
        manifest = satellite_refresh.read_json(revision / 'manifest.json')
        listed = manifest.get('dates')
        if (manifest.get('revision') != str(job.revision_id) or not isinstance(listed, list)
                or not listed or not all(isinstance(d, str) and satellite.DATE_DIR_RE.fullmatch(d) for d in listed)):
            self.stdout.write('  Satellite manifest missing or invalid — keep legacy imagery.')
            return
        dates = set(listed)
        available = set()
        for day in dates:
            directory = revision / day
            files = (directory / name for name in satellite.EXPECTED_TIFFS)
            if not directory.is_symlink() and all(not p.is_symlink() and p.is_file() for p in files):
                available.add(day)
        selected = {str(day) for day in SatelliteSeason.objects.filter(
            region=region, date__isnull=False).values_list('date', flat=True)}
        self.stdout.write(f'  Satellite dates: {len(available)} complete, {len(dates)} listed')
        missing = (dates | selected) - available
        if missing:
            self.stdout.write('  Missing or incomplete dates: ' + ', '.join(sorted(missing)))
        self._parcel_products(region, revision, dates)
        copies = _legacy_tiffs(root, revision, dates)
        self.stdout.write(f'  Legacy TIFFs (SHA-256): {copies["duplicates"]} duplicate files ({copies["bytes"]} bytes), '
                          f'{copies["linked"]} hard-linked, {copies["different"]} different, '
                          f'{copies["unmatched"]} unmatched, {copies["skipped"]} skipped')

    def _parcel_products(self, region, revision, dates):
        summary = satellite_refresh.read_json(revision / 'timeseries.json')
        inputs = satellite_refresh.map_inputs(region.pk)
        fingerprint = parcel_snapshot_key(inputs.parcels)
        mask = revision / 'parcel-mask.tif'
        try:
            with rasterio.open(mask) as src:
                mask_matches = src.tags().get('parcel_snapshot') == fingerprint
            grid = satellite_grid.Grid.read(mask)
        except (OSError, ValueError, rasterio.errors.RasterioError, satellite.SatelliteError):
            self.stdout.write('  Satellite mask missing or unreadable — keep legacy imagery.')
            return
        current = (mask_matches and summary.get('schema_version') == PARCEL_SCHEMA_VERSION
                   and summary.get('parcel_snapshot') == fingerprint and summary.get('dates') == sorted(dates))
        self.stdout.write('  Satellite parcel products: ' + ('current' if current else 'stale or incomplete'))
        outside = {pk for pk, geometry in inputs.parcels if grid.expand(shape(planar_polygon(geometry)).bounds) != grid}
        if outside:
            names = Parcel.objects.filter(pk__in=outside).order_by('name').values_list('name', flat=True)
            self.stdout.write(f'  Parcels outside satellite coverage: {", ".join(names)}')
