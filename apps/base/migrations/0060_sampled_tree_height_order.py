"""Refresh survey rows so the measured flag follows height in cached tables."""
from django.db import migrations
from django.db.models import F


def refresh_sampled_trees(apps, schema_editor):
    alias = schema_editor.connection.alias
    statuses = apps.get_model('base', 'DigestStatus').objects.using(alias)
    statuses.filter(name__startswith='sampled_trees_').update(stale=True, dirty_seq=F('dirty_seq') + 1)
    # Precomputed survey files can exist without a status row.
    surveys = apps.get_model('base', 'Survey').objects.using(alias)
    for survey_id in surveys.values_list('pk', flat=True):
        statuses.get_or_create(name=f'sampled_trees_{survey_id}', defaults={'stale': True, 'dirty_seq': 1})


class Migration(migrations.Migration):
    dependencies = [('base', '0059_parcel_link_digests')]
    operations = [migrations.RunPython(refresh_sampled_trees, migrations.RunPython.noop)]
