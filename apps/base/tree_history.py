"""One frozen, parent-bound history event per tree operation."""
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from simple_history.signals import pre_create_historical_record

from apps.base.history import record_operation
from apps.base.models import HarvestPlanItem, Region, Sample, Survey, Tree, TreeMark, TreeSample
from apps.base.tree_recalculation import snapshot_values


SAMPLE_RELATIONS = ('sample__survey', 'sample__sample_area', 'parcel__region', 'tree__species')
MARK_RELATIONS = ('parcel__region', 'tree__species')


def snapshot(row):
    """Keep stable IDs for recovery and readable names for later display."""
    tree, parcel = row.tree, row.parcel
    fields = ('number', 'd_cm', 'h_m', 'h_measured', 'volume_m3', 'mass_q', 'lat', 'lon', 'acc_m', 'operator')
    if isinstance(row, TreeMark):
        extra = {'date': row.date.isoformat(), 'group': row.group}
    else:
        sample = row.sample
        fields += ('preserved_number', 'shoot', 'standard', 'l10_mm', 'pressler_coeff', 'note')
        extra = {
            'sample_id': sample.pk, 'date': sample.date.isoformat(),
            'survey_id': sample.survey_id, 'survey': sample.survey.name,
            'area_id': sample.sample_area_id, 'area': sample.sample_area.number if sample.sample_area_id else None,
        }
    return {
        'tree_id': row.tree_id, 'species_id': tree.species_id, 'species': tree.species.common_name,
        'coppice': tree.coppice, 'estimated_birth_year': tree.estimated_birth_year,
        'region_id': parcel.region_id, 'region': parcel.region.name,
        'parcel_id': parcel.pk, 'parcel': parcel.name,
        **snapshot_values({key: getattr(row, key) for key in fields}), **extra,
    }


def correction(row, before, after):
    """The shared identity and location of a recalculated or relabeled row."""
    context = {
        'species_id': row.tree.species_id, 'species': row.tree.species.common_name, 'd_cm': row.d_cm,
        'region_id': row.parcel.region_id,
        'region': row.parcel.region.name, 'parcel': row.parcel.name,
        'date': (row.date if isinstance(row, TreeMark) else row.sample.date).isoformat(),
    }
    if isinstance(row, TreeSample):
        context.update(sample_id=row.sample_id, survey_id=row.sample.survey_id, area_id=row.sample.sample_area_id,
                       area=row.sample.sample_area.number if row.sample.sample_area_id else None,
                       shoot=row.shoot, preserved_number=row.preserved_number)
    return {'row_id': row.pk, 'tree_id': row.tree_id, 'number': row.number, 'parcel_id': row.parcel_id,
            'context': context, 'before': snapshot_values(before), 'after': snapshot_values(after)}


def record(parent, user, changes, *, action='~', **metadata):
    """Explicit batch history skips the normal save signals and parent clocks."""
    field = 'mark_changes' if isinstance(parent, HarvestPlanItem) else 'sample_changes'
    info = {'action': action, 'count': len(changes), **metadata}
    record_operation(parent, user, {'trees': info}, **{field: changes or None})


def record_import(parent, user, count):
    if count:
        # Import may also have changed the intervention state and marked total.
        parent.refresh_from_db()
        record(parent, user, [], action='+', imported=count)


def record_edit(parent, user, row, before):
    """Compare the stored values including database decimal precision."""
    relations = MARK_RELATIONS if isinstance(row, TreeMark) else SAMPLE_RELATIONS
    after = snapshot(type(row).objects.select_related(*relations).get(pk=row.pk))
    if before == after:
        return
    change = {'row_id': row.pk, 'before': before, 'after': after}
    if (before['tree_id'] == after['tree_id']
            and any(before[key] != after[key] for key in ('species_id', 'estimated_birth_year'))):
        # Other visits and marks share the physical tree. Identify them once,
        # without recording a fictitious edit to every previous measurement.
        visits = TreeSample.objects.filter(tree_id=row.tree_id)
        marks = TreeMark.objects.filter(tree_id=row.tree_id)
        if isinstance(row, TreeSample):
            visits = visits.exclude(pk=row.pk)
        else:
            marks = marks.exclude(pk=row.pk)
        change['related_samples'] = list(visits.order_by('pk').values(
            'id', 'sample__survey_id', 'sample__survey__name'))
        change['related_marks'] = list(marks.order_by('pk').values('id', 'harvest_plan_item_id'))
    record(parent, user, [change])


def deletions(rows):
    return [{'row_id': row.pk, 'before': snapshot(row)} for row in rows]


def record_delete(parent, user, changes):
    """Marks and PAI also clean up physical trees if no other rows use them."""
    removed = []
    if isinstance(parent, (Region, HarvestPlanItem)):
        ids = {change['before']['tree_id'] for change in changes}
        removed = sorted(ids - set(Tree.objects.filter(pk__in=ids).values_list('pk', flat=True)))
    record(parent, user, changes, action='-', deleted_trees=removed)


@receiver(pre_delete, sender=Survey)
def capture_survey(sender, instance, using, **kwargs):
    # The deletion record itself is written after Django removes child rows.
    visits = Sample.objects.using(using).filter(survey=instance).order_by('pk')
    instance._audit_visits = [
        {'id': pk, 'date': date.isoformat(), 'area_id': area, 'area': number}
        for pk, date, area, number in visits.values_list('pk', 'date', 'sample_area_id', 'sample_area__number')
    ]
    rows = TreeSample.objects.using(using).filter(sample__survey=instance).select_related(*SAMPLE_RELATIONS)
    instance._audit_samples = deletions(rows.order_by('pk').iterator(chunk_size=500))


@receiver(pre_create_historical_record, sender=Survey.history.model)
def attach_survey(sender, instance, history_instance, **kwargs):
    if history_instance.history_type == '-' and instance._audit_visits:
        history_instance.sample_changes = instance._audit_samples
        history_instance.audit_context['trees'] = {
            'action': '-', 'count': len(instance._audit_samples), 'visits': instance._audit_visits,
        }
