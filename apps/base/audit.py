"""Controllo's field allowlist and localized projection of frozen history."""
from collections import defaultdict
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from itertools import chain

from django.db.models import Case, F, JSONField, Value, When, Window
from django.db.models.functions import RowNumber
from django.utils import formats, timezone

from apps.base.history import public_username, reference_fields, reference_label, reference_objects, target_model
from config import strings as S
from config.constants import (
    DIAMETER_CLASS_CENTERED, DIAMETER_CLASS_SHIFTED_DOWN, DIAMETER_CLASS_SHIFTED_UP,
    ECLASS_DEFAULT_BASELINE, FIELD_ARCHIVED, FIELD_DIAMETER_CLASS_MODE, FIELD_VOLUME_M3,
)

_ACTION_MAP = {'+': S.AUDIT_INSERT, '~': S.AUDIT_UPDATE, '-': S.AUDIT_DELETE}
_AUDIT_BASELINE_REASON = 'initial-audit-baseline'


def tracked_models() -> set:
    """Every model registered with django-simple-history (i.e. auditable).

    Detected structurally — a tracked model exposes a `HistoryManager` on
    its `history` attribute — so the audit can never silently drift from the
    set of `HistoricalRecords()` declarations.
    """
    from django.apps import apps
    from simple_history.manager import HistoryManager
    return {m for m in apps.get_models()
            if isinstance(getattr(m, 'history', None), HistoryManager)}


def audit_configs() -> list:
    """Public field labels for each tracked model, checked against the registry."""
    from apps.base.models import (
        Crew, Eclass, HarvestPlan, HarvestPlanItem, HarvestTransition, HypsoParam, HypsoParamSet,
        MapFeature, Observation, ObservationCategory, Parcel, ParcelPlanDetail, Region, RoadType,
        SampleArea, SampleGrid,
        SatelliteCredentials, SiteSettings, Species, Survey, TerrainDataset, TerrainRefresh,
        Tractor, User, VolumeEquation,
    )
    from apps.ipso.models import IpsoUpload
    from apps.mannesi.models import ProductionCredit, WorkHour
    from apps.prelievi.models import Harvest

    return [
        (VolumeEquation, S.VOLUME_EQUATION, {
            'species_id': S.COL_SPECIES, 'proxy_species_id': S.EQUATION_REFERENCE,
            'b0': S.COL_B0, 'b1': S.COL_B1, 'b2': S.COL_B2, 'source': S.COL_SOURCE,
        }),
        (Harvest, S.TABLE_HARVEST, {
            'date': S.COL_DATE, 'region_id': S.COL_REGION, 'parcel_id': S.COL_PARCEL,
            'crew_id': S.COL_CREW, 'product_id': S.COL_PRODUCT,
            'mass_q': S.COL_QUINTALS, FIELD_VOLUME_M3: S.COL_VOLUME_M3,
            'record1': S.COL_VDP,
            'record2': S.COL_PROT,
            'damaged': S.FLAG_DAMAGED, 'unhealthy': S.FLAG_UNHEALTHY,
            'psr': S.FLAG_PSR, 'note': S.COL_EXTRA_NOTE,
            'harvest_plan_item_id': S.COL_HARVEST_PLAN,
        }),
        (User, S.TABLE_USER, {
            'username': S.LABEL_USERNAME, 'role': S.LABEL_ROLE,
            'first_name': S.LABEL_FIRST_NAME, 'last_name': S.LABEL_LAST_NAME,
            'login_method': S.LABEL_LOGIN_METHOD,
            'landing_page': S.LABEL_LANDING_PAGE,
            'is_active': S.COL_ACTIVE,
        }),
        (SiteSettings, S.TABLE_SITE_SETTINGS, {
            'default_landing_page': S.LABEL_DEFAULT_LANDING_PAGE,
            FIELD_DIAMETER_CLASS_MODE: S.LABEL_DIAMETER_CLASS_MODE,
        }),
        (SatelliteCredentials, S.SATELLITE_CREDENTIALS, {'version': S.SATELLITE_CREDENTIALS_REVISION}),
        (Crew, S.TABLE_CREW, {
            'name': S.LABEL_NAME, 'notes': S.LABEL_NOTES,
            'active': S.COL_ACTIVE,
        }),
        (Tractor, S.TABLE_TRACTOR, {
            'name': S.LABEL_TRACTOR_NAME,
            'manufacturer': S.LABEL_MANUFACTURER,
            'model': S.LABEL_MODEL, 'year': S.COL_YEAR,
            'active': S.COL_ACTIVE,
        }),
        (Species, S.TABLE_SPECIES, {
            'common_name': S.LABEL_NAME,
            'latin_name': S.COL_LATIN_NAME, 'sort_order': S.CSV_COL_SORT_ORDER,
            'density': S.LABEL_DENSITY,
            'botanical_type': S.COL_BOTANICAL_TYPE,
            'pressler_default': S.COL_PRESSLER,
            'minor': S.COL_MINOR,
            'active': S.COL_ACTIVE,
        }),
        (ObservationCategory, S.TABLE_OBSERVATION_CATEGORY, {
            'name': S.LABEL_NAME,
            'sort_order': S.CSV_COL_SORT_ORDER,
            'active': S.COL_ACTIVE,
        }),
        (Region, S.COL_REGION, {'name': S.LABEL_NAME, 'description': S.COL_DESCRIPTION}),
        (TerrainRefresh, S.TERRAIN_REFRESH_AUDIT, {
            'region_id': S.COL_REGION, 'state': S.COL_STATE,
        }),
        (TerrainDataset, S.TERRAIN_DATASET, {
            'name': S.LABEL_NAME, 'active': S.COL_ACTIVE,
            'version': S.TERRAIN_DATASET_REVISION,
        }),
        (MapFeature, S.MAP_FEATURE.capitalize(), {
            'id': S.COL_ID, 'parcel_id': S.COL_PARCEL, 'version': S.COL_MAP_REVISION,
            'name': S.LABEL_NAME, 'road_type_id': S.TABLE_ROAD_TYPE, 'region_id': S.COL_REGION,
            'published': S.MAP_PUBLISHED,
        }),
        (Eclass, S.ECLASS.capitalize(), {
            'name': S.LABEL_NAME, 'description': S.COL_DESCRIPTION,
            'coppice': S.CSV_COL_COPPICE, 'min_harvest_volume': S.CSV_COL_MIN_VOLUME,
        }),
        (RoadType, S.TABLE_ROAD_TYPE, {
            'name': S.LABEL_NAME, 'description': S.COL_DESCRIPTION,
            'sort_order': S.CSV_COL_SORT_ORDER, 'active': S.COL_ACTIVE,
        }),
        (Observation, S.TABLE_OBSERVATION, {
            FIELD_ARCHIVED: S.COL_ARCHIVED,
            'date': S.COL_DATE,
            'region_id': S.COL_REGION,
            'text': S.COL_TEXT,
            'lat': S.COL_LAT,
            'lon': S.COL_LON,
            'acc_m': S.CSV_COL_ACC_M,
            'operator': S.COL_OPERATOR,
            'source': S.COL_SOURCE,
            'upload_session_id': S.COL_UPLOAD_SESSION,
            'client_record_id': S.COL_CLIENT_RECORD_ID,
            'import_fingerprint': S.COL_IMPORT_FINGERPRINT,
            'created_by_id': S.COL_USER,
        }),
        (HarvestPlan, S.TABLE_HARVEST_PLAN, {
            'name': S.LABEL_NAME, 'year_start': S.COL_YEAR_START,
            'year_end': S.COL_YEAR_END, 'description': S.COL_DESCRIPTION,
            'active': S.COL_ACTIVE,
        }),
        (HarvestPlanItem, S.TABLE_HARVEST_PLAN_ITEM, {
            'harvest_plan_id': S.COL_HARVEST_PLAN,
            'region_id': S.COL_REGION, 'parcel_id': S.COL_PARCEL,
            'state': S.COL_STATE, 'year_planned': S.COL_YEAR_PLANNED,
            'date_actual': S.AUDIT_DATE_ACTUAL,
            'volume_planned_m3': S.COL_VOLUME_PLANNED,
            'intervention_area_ha': S.COL_INTERVENTION_AREA_HA,
            'damaged': S.FLAG_DAMAGED, 'unhealthy': S.FLAG_UNHEALTHY,
            'psr': S.FLAG_PSR, 'note': S.COL_NOTE,
        }),
        (ParcelPlanDetail, S.TABLE_PARCEL_PLAN_DETAIL, {
            'harvest_plan_id': S.COL_HARVEST_PLAN, 'parcel_id': S.COL_PARCEL,
            'harvest_detail_id': S.COL_PERIOD_Y,
        }),
        (HarvestTransition, S.TABLE_HARVEST_TRANSITION, {
            'harvest_plan_item_id': S.COL_WORKSITE,
            'open': S.LABEL_WORKSITE_OPENED,
            'date': S.COL_DATE, 'note': S.COL_NOTE,
        }),
        (Parcel, S.TABLE_PARCEL, {
            'name': S.COL_PARCEL, 'region_id': S.COL_REGION,
            'eclass_id': S.COL_CLASS, 'area_ha': S.COL_AREA_HA,
            'ave_age': S.COL_AVE_AGE, 'location_name': S.COL_LOCATION,
            'altitude_min_m': S.COL_ALT_MIN,
            'altitude_max_m': S.COL_ALT_MAX, 'aspect': S.COL_ASPECT,
            'grade_pct': S.COL_GRADE_PCT, 'desc_veg': S.COL_DESC_VEG,
            'desc_geo': S.COL_DESC_GEO,
            'cutting_plan': S.COL_CUTTING_PLAN,
            'harvest_mechanism': S.COL_HARVEST_MECHANISM,
            'intervention_interval': S.COL_INTERVENTION_INTERVAL,
            'standards_per_ha': S.COL_STANDARDS_PER_HA,
        }),
        (SampleGrid, S.TABLE_SAMPLE_GRID, {
            'name': S.LABEL_NAME, 'description': S.COL_DESCRIPTION,
        }),
        (SampleArea, S.TABLE_SAMPLE_AREA, {
            'sample_grid_id': S.COL_GRID, 'number': S.COL_NUMBER,
            'parcel_id': S.COL_PARCEL, 'lat': S.COL_LAT, 'lon': S.COL_LON,
            'altitude_m': S.COL_ALT, 'r_m': S.COL_RADIUS,
            'note': S.COL_NOTE,
        }),
        (Survey, S.TABLE_SURVEY, {
            'name': S.LABEL_NAME, 'sample_grid_id': S.COL_GRID,
            'description': S.COL_DESCRIPTION, 'active': S.COL_ACTIVE,
        }),
        (HypsoParamSet, S.TABLE_HYPSO_PARAM_SET, {
            'source': S.COL_HYPSO_SOURCE, 'min_n': S.COL_MIN_N,
            'use_for_height_plots': S.COL_USE_FOR_HEIGHT_PLOTS,
            'superseded_at': S.COL_SUPERSEDED_AT,
        }),
        (HypsoParam, S.TABLE_HYPSO_PARAM, {
            'param_set_id': S.TABLE_HYPSO_PARAM_SET, 'source': S.COL_SOURCE,
            'origin_set_id': S.AUDIT_ORIGIN_SET,
            'region_id': S.COL_REGION, 'species_id': S.COL_SPECIES,
            'func': S.COL_FUNCTION, 'a': S.COL_A, 'b': S.COL_B,
            'n': S.COL_N_REGRESSION, 'r2': S.COL_R2,
        }),
        (WorkHour, S.TABLE_MANNESI_HOURS, {
            'date': S.COL_DATE, 'crew_id': S.COL_CREW,
            'hours': S.COL_HOURS, 'note': S.COL_NOTE,
        }),
        (ProductionCredit, S.TABLE_MANNESI_CREDIT, {
            'date': S.COL_DATE, 'crew_id': S.COL_CREW,
            'mass_q': S.COL_CREDITS_Q, 'note': S.COL_NOTE,
        }),
        (IpsoUpload, S.TABLE_IPSO_UPLOAD, {
            'session_id': S.IPSO_COL_SESSION,
            'mode': S.IPSO_COL_MODE,
            'operator': S.IPSO_COL_OPERATOR,
            'record_count': S.IPSO_COL_RECORDS,
            'record_date': S.COL_DATE,
            'state': S.IPSO_COL_STATE,
            'error_summary': S.IPSO_COL_ERROR,
            'target_type': S.IPSO_COL_TARGET,
            'imported_at': S.IPSO_COL_IMPORTED,
            'imported_by_id': S.IPSO_COL_IMPORTED_BY,
        }),
    ]


_TREE_LABELS = {
    'region': S.COL_REGION, 'parcel': S.COL_PARCEL, 'survey': S.COL_SURVEY, 'area': S.COL_AREA_NUM,
    'date': S.COL_DATE, 'species': S.COL_SPECIES, 'preserved_number': S.CSV_COL_PRESERVED_NUMBER,
    'group': S.COL_GROUP, 'operator': S.COL_OPERATOR, 'shoot': S.COL_COPPICE_SHOOT,
    'coppice': S.CSV_COL_COPPICE, 'standard': S.COL_COPPICE_STD, 'd_cm': S.LABEL_D_CM,
    'h_m': S.LABEL_H_M, 'h_measured': S.LABEL_H_MEASURED, 'volume_m3': S.COL_V_M3,
    'mass_q': S.COL_MASS_Q, 'l10_mm': S.COL_L10_MM, 'pressler_coeff': S.COL_PRESSLER,
    'estimated_birth_year': S.CSV_COL_ESTIMATED_BIRTH_YEAR, 'lat': S.COL_LAT, 'lon': S.COL_LON,
    'acc_m': S.COL_ACC_M, 'note': S.COL_NOTE,
}
_TREE_DECIMALS = {'h_m': 2, 'volume_m3': 4, 'mass_q': 3, 'pressler_coeff': 2}
INLINE_TREES = 3


def tree_text(change, side, *, detail=False):
    values = change.get(side)
    if values is None:
        return ''
    number = values.get('number', change.get('number'))
    identity = S.MARK_UNNUMBERED if number is None else f'{S.COL_NUMBER} {number}'
    if detail and number is None:
        identity += f" · #{change['row_id']}"
    fields = []
    for key, value in {**change.get('context', {}), **values}.items():
        if key not in _TREE_LABELS:
            continue
        if key == 'group' and not value:
            value = S.MARK_NO_GROUP
        elif key in _TREE_DECIMALS:
            value = '-' if value is None else formats.number_format(Decimal(value), _TREE_DECIMALS[key])
        elif value in (None, '') or (key in ('shoot', 'l10_mm') and not value):
            continue
        elif isinstance(value, bool):
            value = S.AUDIT_YES if value else S.AUDIT_NO
        elif isinstance(value, float):
            value = formats.number_format(value, use_l10n=True)
        fields.append(f'{_TREE_LABELS[key]}: {value}')
    if change.get('related_samples'):
        surveys = sorted({row['sample__survey__name'] for row in change['related_samples']})
        fields.append(S.AUDIT_RELATED_SURVEYS.format(', '.join(surveys)))
    if change.get('related_marks'):
        fields.append(S.AUDIT_RELATED_MARKS.format(len(change['related_marks'])))
    return f"{identity}: {', '.join(fields)}"


def _tree_values(model, entry, info, changes, fields, legacy):
    kind = {
        'base.harvestplanitem': S.AUDIT_MARK_METADATA, 'base.survey': S.AUDIT_SAMPLE_MEASUREMENTS,
        'base.region': S.AUDIT_PAI,
    }[model._meta.label_lower]
    context = _format_fields(model, entry, fields, legacy)
    if info.get('imported'):
        return kind, S.AUDIT_TREE_IMPORT, '', _append_audit_note(
            context, S.AUDIT_IMPORTED_COUNT.format(info['imported']))
    # Keep the table readable for a selection spanning thousands of rows.
    # The detail endpoint has the full breakdown, including for older batches.
    def describe(side):
        text = f"{kind}: {info.get('count', len(changes))}"
        if 0 < len(changes) <= INLINE_TREES:
            text += ' — ' + '; '.join(tree_text(change, side) for change in changes)
        return _append_audit_note(context, text)
    if info.get('action') == '-':
        before = describe('before')
        if 'visits' in info:
            before = _append_audit_note(before, S.AUDIT_VISITS.format(len(info['visits'])))
            return S.TABLE_SURVEY, S.AUDIT_DELETE, before, ''
        if 'deleted_trees' in info:
            before = _append_audit_note(before, S.AUDIT_REMOVED_TREES.format(len(info['deleted_trees'])))
        return kind, S.AUDIT_DELETE, before, ''
    return kind, S.AUDIT_UPDATE, describe('before'), describe('after')


def _format_audit_harvest_species(entry) -> str:
    """Render the frozen deletion breakdown without rounding away small masses."""
    parts = []
    for part in entry.species_masses or []:
        mass = Decimal(part['mass_q'])
        places = max(0, -mass.normalize().as_tuple().exponent)
        value = formats.number_format(mass, decimal_pos=places, use_l10n=True)
        parts.append(f"{part['species_name']}: {value}")
    return f"{S.AUDIT_HARVEST_SPECIES_MASSES}: {', '.join(parts)}" if parts else ''


def _legacy_labels(model, entries):
    """Resolve references on pre-snapshot history in sets, including nested names."""
    from apps.base.models import User

    missing = defaultdict(set)
    fields = reference_fields(model)
    for entry in entries:
        if entry.audit_context is not None:
            continue
        if entry.history_user_id:
            missing[User].add(entry.history_user_id)
        for name, field in fields.items():
            if (pk := getattr(entry, name)) is not None:
                missing[field.related_model].add(pk)
        if model._meta.label_lower == 'ipso.ipsoupload' and entry.target_id:
            if target := target_model(entry.target_type):
                missing[target].add(entry.target_id)
    return {(target, pk): S.AUDIT_CURRENT_LABEL.format(reference_label(obj))
            for target, ids in missing.items()
            for pk, obj in reference_objects(target).in_bulk(ids).items()}


def _reference(entry, name, target, legacy):
    pk = getattr(entry, name)
    if entry.audit_context is not None:
        label = entry.audit_context.get('refs', {}).get(name)
    else:
        label = legacy.get((target, pk))
    if not label:
        return f'#{pk}'
    if target._meta.label_lower == 'base.harvestplanitem':
        # Two interventions can share a plan, year and parcel.
        return f'{label} (#{pk})'
    return label


def _actor(entry, legacy):
    from apps.base.models import User

    if entry.audit_context is not None:
        return entry.audit_context.get('actor', {}).get('label', '')
    return legacy.get((User, entry.history_user_id), '')


def _window(model, since):
    """Read the selected events and at most one older row per updated subject."""
    history = model.history.order_by('history_date', 'history_id')
    if model._meta.label_lower == 'base.mapfeature':
        history = history.defer('geometry', 'members')
    for field in ('mark_changes', 'sample_changes'):
        if hasattr(history.model, field):
            # Avoid reading a large batch into Python to display just its count.
            history = history.defer(field).annotate(inline_changes=Case(
                When(audit_context__trees__count__gt=INLINE_TREES, then=Value(None)),
                default=F(field), output_field=JSONField(),
            ))
    if since is None:
        return list(history), {}
    recent = history.filter(history_date__gte=since)
    entries = list(recent)
    if not any(row.history_type == '~' for row in entries):
        return entries, {}
    key = model._meta.pk.attname
    updated = recent.filter(history_type='~').order_by().values(key)
    older = history.filter(history_date__lt=since, **{f'{key}__in': updated})
    latest = older.order_by().alias(position=Window(
        RowNumber(), partition_by=F(key), order_by=[F('history_date').desc(), F('history_id').desc()],
    )).filter(position=1)
    return entries, {getattr(row, key): row for row in latest}


def append_events(model, table_label, field_labels, events, *, since=None):
    """Render events in time order so each update has the correct predecessor."""
    entries, previous = _window(model, since)
    legacy = _legacy_labels(model, chain(previous.values(), entries))
    for entry in entries:
        # The source key can be singleton_id or region_id. entry.pk is the event.
        pk = getattr(entry, model._meta.pk.attname)
        prev = previous.get(pk)
        previous[pk] = entry
        if entry.history_change_reason in (_AUDIT_BASELINE_REASON, ECLASS_DEFAULT_BASELINE):
            continue
        changes = getattr(entry, 'inline_changes', None)
        context = entry.audit_context or {}
        info = context.get('trees')
        if changes or info:
            table, action, before, after = _tree_values(model, entry, info or {}, changes or [], field_labels, legacy)
        elif walk := context.get('forgotten_walk'):
            table, action = S.IPSO_MODE_POINTS_LABEL, S.AUDIT_DELETE
            before = _append_audit_note(f"{S.IPSO_COL_SESSION}: {walk['session_id']}", _walk_text(walk))
            if walk['operator']:
                before = _append_audit_note(before, f"{S.COL_OPERATOR}: {walk['operator']}")
            after = ''
        else:
            row = _event_values(model, entry, prev, field_labels, legacy)
            if row is None:
                continue
            table = table_label
            action, before, after = row
        ts = entry.history_date.astimezone(dt_timezone.utc).isoformat(timespec='microseconds')
        label = _local_datetime(entry.history_date)
        identity = f'{model._meta.label_lower}:{entry.history_id}'
        details = bool(changes or info and (info['count'] or info.get('visits')))
        events.append((entry.history_date, model._meta.label_lower, entry.history_id,
                       [identity, ts, _actor(entry, legacy), table, action, before, after, label, details]))


def _event_values(model, entry, prev, fields, legacy):
    ht = entry.history_type
    if (ht == '~' and model._meta.label_lower == 'base.observation'
            and ((prev and prev.archived != entry.archived) or (entry.audit_context or {}).get('observation'))):
        action = S.AUDIT_ARCHIVE if entry.archived else S.AUDIT_RESTORE
        return (action, _format_fields(model, prev, fields, legacy) if prev else '',
                _format_fields(model, entry, fields, legacy))
    if ht == '~' and prev is not None:
        return _format_update(model, prev, entry, fields, legacy)
    text = _format_fields(model, entry, fields, legacy)
    if (ht == '~' and model._meta.label_lower == 'base.terraindataset'
            and entry.audit_context is None and entry.version == 1 and entry.current_revision_id):
        # Earlier imports wrote the first snapshot only after attaching revision 1.
        return S.AUDIT_INSERT, '', text
    if ht == '-':
        if model._meta.label_lower == 'prelievi.harvest':
            text = _append_audit_note(text, _format_audit_harvest_species(entry))
        return S.AUDIT_DELETE, text, ''
    return _ACTION_MAP[ht], '', text


def _format_update(model, prev, current, fields, legacy):
    # Decide visibility using the stored values. Display labels can be
    # duplicated, change over time or round to the same displayed number.
    keys = list(fields)
    if model._meta.label_lower == 'ipso.ipsoupload':
        keys.append('target_id')
    old_shares = (current.audit_context or {}).get('previous_shares')
    changed = old_shares is not None or any(getattr(prev, key) != getattr(current, key) for key in keys)
    user = model._meta.label_lower == 'base.user'
    password = user and current.password_changed
    email = user and prev.email != current.email
    if not (changed or password or email):
        return None
    before = _format_fields(model, prev, fields, legacy, shares=old_shares)
    after = _format_fields(model, current, fields, legacy) if changed or email else ''
    if email:
        after = _append_audit_note(after, S.AUDIT_EMAIL_CHANGED)
    if password:
        after = _append_audit_note(after, S.PASSWORD_CHANGED)
    return S.AUDIT_UPDATE, before, after


def _append_audit_note(text, note):
    return '; '.join(filter(None, (text, note)))


def _walk_text(result):
    name = result['point_set_name']
    if 'source_id' not in result:
        return name
    return (f"{name} (#{result['source_id']}); {S.COL_REGION}: {result['region']}; "
            f"{S.AUDIT_POINTS}: {result['point_count']}")


def _format_fields(model, entry, fields, legacy, *, shares=None):
    parts = []
    refs = reference_fields(model)
    for key, label in fields.items():
        value = getattr(entry, key)
        if value is None or value == '':
            continue
        if key in refs:
            rendered = _reference(entry, key, refs[key].related_model, legacy)
        elif key == 'username':
            rendered = public_username(value, entry.id)
        else:
            rendered = _format_value(model._meta.get_field(key), value)
            if key == 'target_type' and entry.target_id is not None:
                if target := target_model(entry.target_type):
                    rendered += ' — ' + _reference(entry, 'target_id', target, legacy)
        parts.append(f'{label}: {rendered}')
    context = entry.audit_context or {}
    if shares is None:
        shares = context.get('shares')
    if shares:
        for key, label in (('species', S.COL_SPECIES), ('tractors', S.AUDIT_MACHINERY)):
            if shares[key]:
                values = ', '.join(f"{part['name']}: {part['percent']}%" for part in shares[key])
                parts.append(f'{label}: {values}')
    if context.get('configured') is False:
        parts.append(S.AUDIT_CREDENTIALS_REMOVED)
    if surveys := context.get('surveys'):
        parts.append(f"{S.TABLE_SURVEY}: " + ', '.join(obj['name'] for obj in surveys))
    if observation := context.get('observation'):
        categories = ', '.join(item['name'] for item in observation['categories'])
        photos = ', '.join(f"#{item['id']}" for item in observation['photos'])
        if categories:
            parts.append(f'{S.COL_OBSERVATION_CATEGORIES}: {categories}')
        if photos:
            parts.append(f'{S.COL_PHOTO_COUNT}: {photos}')
    if model._meta.label_lower == 'ipso.ipsoupload':
        result = entry.import_result or {}
        if result.get('point_set_name'):
            parts.append(_walk_text(result))
        if 'imported' in result and not result.get('excluded_count'):
            parts.append(S.AUDIT_IMPORTED_COUNT.format(result['imported']))
        if skipped := result.get('skipped_duplicates'):
            parts.append(S.AUDIT_IPSO_SKIPPED.format(skipped))
    return '; '.join(parts)


def _local_datetime(value):
    return timezone.localtime(value).strftime('%Y-%m-%d %H:%M:%S')


def _format_value(field, value):
    if field.name == 'role':
        from apps.base.models import Role
        return {Role.ADMIN: S.LABEL_ROLE_ADMIN, Role.WRITER: S.LABEL_ROLE_WRITER,
                Role.READER: S.LABEL_ROLE_READER}.get(value, value)
    if field.name == FIELD_DIAMETER_CLASS_MODE:
        return {DIAMETER_CLASS_CENTERED: S.AUDIT_DIAMETER_CENTERED,
                DIAMETER_CLASS_SHIFTED_UP: S.AUDIT_DIAMETER_UP,
                DIAMETER_CLASS_SHIFTED_DOWN: S.AUDIT_DIAMETER_DOWN}.get(value, value)
    if field.choices:
        return str(dict(field.flatchoices).get(value, value))
    if isinstance(value, datetime):
        return _local_datetime(value)
    if isinstance(value, bool):
        return S.AUDIT_YES if value else S.AUDIT_NO
    if isinstance(value, (Decimal, float)):
        return formats.number_format(value, use_l10n=True)
    return str(value)
