from django.db import migrations, models
from django.db.models import F


def refresh_observations(apps, schema_editor):
    statuses = apps.get_model('base', 'DigestStatus').objects.using(schema_editor.connection.alias)
    for name in ('observations', 'audit'):
        row, created = statuses.get_or_create(name=name, defaults={'stale': True, 'dirty_seq': 1})
        if not created:
            statuses.filter(pk=row.pk).update(stale=True, dirty_seq=F('dirty_seq') + 1)


class Migration(migrations.Migration):
    dependencies = [('base', '0060_sampled_tree_height_order')]
    operations = [
        migrations.AddField(
            model_name='observation', name='archived', field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='historicalobservation', name='archived', field=models.BooleanField(default=False),
        ),
        migrations.RunPython(refresh_observations, refresh_observations),
    ]
