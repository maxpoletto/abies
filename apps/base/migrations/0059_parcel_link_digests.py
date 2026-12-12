from django.db import migrations
from django.db.models import F, Q


def refresh_parcel_links(apps, schema_editor):
    alias = schema_editor.connection.alias
    statuses = apps.get_model('base', 'DigestStatus').objects.using(alias)
    statuses.filter(
        Q(name='harvest_plan_items') | Q(name__startswith='sampled_trees_')
        | Q(name__startswith='mark_trees_'),
    ).update(stale=True, dirty_seq=F('dirty_seq') + 1)

    # Precomputed files can exist without status rows, including empty files.
    statuses.get_or_create(name='harvest_plan_items', defaults={'stale': True, 'dirty_seq': 1})
    for model, prefix in [('Survey', 'sampled_trees_'), ('HarvestPlanItem', 'mark_trees_')]:
        for object_id in apps.get_model('base', model).objects.using(alias).values_list('pk', flat=True):
            statuses.get_or_create(name=f'{prefix}{object_id}', defaults={'stale': True, 'dirty_seq': 1})


class Migration(migrations.Migration):
    dependencies = [('base', '0058_sample_bulk_edit_history')]
    operations = [migrations.RunPython(refresh_parcel_links, migrations.RunPython.noop)]
