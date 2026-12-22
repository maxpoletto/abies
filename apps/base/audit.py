"""Controllo's field allowlist and localized projection of frozen history."""
from datetime import timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.utils import formats, timezone

from config import strings as S
from config.constants import (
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
    """`(model, table_label, {field: label})` for every audited model.

    Every model carrying `HistoricalRecords()` MUST appear here so its
    writes surface in the Controllo log; `generate_audit()` asserts this
    against `tracked_models()`, and the contract is locked by
    `test_audit_covers_all_tracked_models`.  To stop auditing a model,
    remove its `HistoricalRecords()` (as done for Sample/Tree/TreeSample/
    TreeMark, whose bulk imports would swamp the log) — do not
    just drop it here.

    Field maps are selective: only domain-meaningful fields are shown.
    """
    from apps.base.models import (
        Crew, Eclass, HarvestPlan, HarvestPlanItem, HarvestTransition, HypsoParam, HypsoParamSet,
        MapFeature, Observation, ObservationCategory, Parcel, Region, RoadType, SampleArea, SampleGrid,
        SatelliteCredentials, SiteSettings, Species, Survey, TerrainDataset, TerrainRefresh,
        Tractor, User, VolumeEquation,
    )
    from apps.ipso.models import IpsoUpload
    from apps.mannesi.models import ProductionCredit, WorkHour
    from apps.prelievi.models import Harvest

    return [
        (VolumeEquation, S.VOLUME_EQUATION, {
            'species_id': S.COL_SPECIES, 'proxy_species_id': S.COL_SPECIES,
            'b0': 'b0', 'b1': 'b1', 'b2': 'b2', 'source': S.COL_SOURCE,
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
            'latin_name': S.COL_LATIN_NAME,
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
            'id': 'ID', 'parcel_id': S.COL_PARCEL, 'version': S.COL_MAP_REVISION,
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
            'volume_planned_m3': S.COL_VOLUME_PLANNED,
            'intervention_area_ha': S.COL_INTERVENTION_AREA_HA,
            'damaged': S.FLAG_DAMAGED, 'unhealthy': S.FLAG_UNHEALTHY,
            'psr': S.FLAG_PSR, 'note': S.COL_NOTE,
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
            'param_set_id': S.TABLE_HYPSO_PARAM_SET,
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
            'operator_name': S.IPSO_COL_OPERATOR,
            'record_count': S.IPSO_COL_RECORDS,
            'record_date': S.COL_DATE,
            'state': S.IPSO_COL_STATE,
            'error_summary': S.IPSO_COL_ERROR,
            'target_type': S.IPSO_COL_TARGET,
            'imported_at': S.IPSO_COL_IMPORTED,
            'imported_by_id': S.IPSO_COL_IMPORTED_BY,
        }),
    ]


def append_events(model, manager, table_label, field_labels, events):
    """Append events with full timestamps and stable cross-model identities."""
    prev_map: dict[int, object] = {}
    value_cache: dict[tuple[object, object], object | None] = {}
    source_pk = model._meta.pk.attname

    for entry in manager.select_related('history_user').order_by('history_date', 'history_id'):
        # The original row's key may be singleton_id; entry.pk instead
        # identifies the individual history event.
        pk = getattr(entry, source_pk)
        # Migration snapshots establish the before value for existing rows;
        # they are not user writes and must not appear as new audit events.
        if entry.history_change_reason in (_AUDIT_BASELINE_REASON, ECLASS_DEFAULT_BASELINE):
            prev_map[pk] = entry
            continue
        ht = entry.history_type
        user = ''
        if entry.history_user:
            u = entry.history_user
            user = f'{u.first_name} {u.last_name}'.strip() or u.username

        ts = entry.history_date.astimezone(dt_timezone.utc).isoformat(timespec='microseconds')
        label = timezone.localtime(entry.history_date).strftime('%Y-%m-%d %H:%M:%S')
        action = _ACTION_MAP.get(ht, ht)

        changes = getattr(entry, 'mark_changes', None) or getattr(entry, 'sample_changes', None)
        if changes:
            context = _format_fields(model, entry, field_labels, value_cache)
            label = S.AUDIT_SAMPLE_MEASUREMENTS if getattr(entry, 'sample_changes', None) else S.AUDIT_MARK_METADATA
            row = tuple(_append_audit_note(context, _format_audit_tree_changes(changes, side, label))
                        for side in ('before', 'after'))
        elif ht == '+':
            row = ('', _format_fields(model, entry, field_labels, value_cache))
        elif ht == '~' and pk in prev_map:
            row = _format_update(
                model, prev_map[pk], entry, field_labels, value_cache,
            )
        elif ht == '-':
            before = _format_fields(model, entry, field_labels, value_cache)
            if model._meta.label_lower == 'prelievi.harvest':
                summary = _format_audit_harvest_species(entry)
                if summary:
                    before = _append_audit_note(before, summary)
            row = (before, '')
        else:
            row = ('', _format_fields(model, entry, field_labels, value_cache))

        if row is None:
            prev_map[pk] = entry
            continue
        before, after = row

        identity = f'{model._meta.label_lower}:{entry.history_id}'
        events.append((entry.history_date, model._meta.label_lower, entry.history_id,
                       [identity, ts, user, table_label, action, before, after, label]))
        prev_map[pk] = entry


def _format_audit_tree_changes(changes, side, label) -> str:
    labels = {'group': S.COL_GROUP, 'operator': S.COL_OPERATOR,
              'h_m': S.COL_H_M, 'volume_m3': S.COL_V_M3, 'mass_q': S.COL_MASS_Q}
    decimals = {'h_m': 2, 'volume_m3': 4, 'mass_q': 3}
    rows = []
    for change in changes:
        fields = []
        for key, value in change[side].items():
            if key == 'group' and not value:
                value = S.MARK_NO_GROUP
            elif key in decimals:
                value = '-' if value is None else formats.number_format(Decimal(value), decimals[key])
            fields.append(f'{labels[key]}: {value}')
        number = change.get('number')
        identity = S.MARK_UNNUMBERED if number is None else f'{S.COL_NUMBER} {number}'
        context = change.get('context', {})
        context_labels = {'region': S.COL_REGION, 'parcel': S.COL_PARCEL,
                          'area': S.COL_AREA_NUM, 'date': S.COL_DATE, 'shoot': S.COL_COPPICE_SHOOT}
        details = [f'{context_labels[key]} {value}' for key, value in context.items() if value not in (None, '', 0)]
        if details:
            identity = f"{identity} ({', '.join(details)})"
        rows.append(f"{identity}: {', '.join(fields)}")
    return f"{label}: {'; '.join(rows)}"


def _format_audit_harvest_species(entry) -> str:
    """Render the frozen deletion breakdown without rounding away small masses."""
    parts = []
    for part in entry.species_masses or []:
        mass = Decimal(part['mass_q'])
        places = max(0, -mass.normalize().as_tuple().exponent)
        value = formats.number_format(mass, decimal_pos=places, use_l10n=True)
        parts.append(f"{part['species_name']}: {value}")
    return f"{S.AUDIT_HARVEST_SPECIES_MASSES}: {', '.join(parts)}" if parts else ''


def _format_fields(model, entry, field_labels: dict, value_cache: dict) -> str:
    """Format all tracked fields as 'label: value; ...'."""
    parts = []
    for field, label in field_labels.items():
        val = getattr(entry, field, None)
        if val is not None and val != '':
            if model._meta.label_lower == 'ipso.ipsoupload' and field == 'target_type':
                rendered = _format_audit_upload_target(entry, value_cache)
            else:
                rendered = _format_audit_value(model, field, val, value_cache)
            parts.append(f'{label}: {rendered}')
    return '; '.join(parts)


def _format_update(
        model, prev, current, field_labels: dict, value_cache: dict,
) -> tuple[str, str] | None:
    """Format updates as full before/after records, or skip noise-only writes."""
    before = _format_fields(model, prev, field_labels, value_cache)
    after = _format_fields(model, current, field_labels, value_cache)
    password_changed = _user_password_changed(model, prev, current)

    if before != after:
        if password_changed:
            after = _append_audit_note(after, S.PASSWORD_CHANGED)
        return before, after
    if password_changed:
        return '', S.PASSWORD_CHANGED
    return None


def _user_password_changed(model, prev, current) -> bool:
    if model._meta.label_lower != 'base.user':
        return False
    return getattr(prev, 'password', None) != getattr(current, 'password', None)


def _append_audit_note(text: str, note: str) -> str:
    if not text:
        return note
    return f'{text}; {note}'


def _model_field(model, field_name: str):
    """Return the model field represented by an audit field name."""
    try:
        return model._meta.get_field(field_name)
    except FieldDoesNotExist:
        if field_name.endswith('_id'):
            try:
                return model._meta.get_field(field_name[:-3])
            except FieldDoesNotExist:
                return None
        return None


def _format_audit_value(model, field_name: str, value, value_cache: dict) -> str:
    """Render audit values as operator-readable labels where possible."""
    if value is None or value == '':
        return ''

    field = _model_field(model, field_name)
    if isinstance(field, models.ForeignKey):
        return _format_audit_fk(field.remote_field.model, value, value_cache)
    if field is not None and field.choices:
        choices = dict(field.flatchoices)
        return str(choices.get(value, value))
    if isinstance(field, models.BooleanField):
        return 'sì' if value else 'no'
    return str(value)


def _format_audit_upload_target(entry, value_cache):
    from apps.base.models import HarvestPlanItem, Survey
    from apps.ipso.models import IpsoUploadTargetType

    label = dict(IpsoUploadTargetType.choices).get(entry.target_type, entry.target_type)
    target_model = {
        IpsoUploadTargetType.HARVEST_PLAN_ITEM: HarvestPlanItem,
        IpsoUploadTargetType.SURVEY: Survey,
    }.get(entry.target_type)
    if target_model is not None and entry.target_id is not None:
        return f'{label} — {_format_audit_fk(target_model, entry.target_id, value_cache)}'
    return label


def _format_audit_fk(related_model, pk, value_cache: dict) -> str:
    cache_key = (related_model, pk)
    if cache_key not in value_cache:
        value_cache[cache_key] = related_model.objects.filter(pk=pk).first()
    obj = value_cache[cache_key]
    if obj is None:
        return f'#{pk}'
    if hasattr(obj, 'username'):
        full_name = f'{obj.first_name} {obj.last_name}'.strip()
        return full_name or obj.username
    return str(obj)
