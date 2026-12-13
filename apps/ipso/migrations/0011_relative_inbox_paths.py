"""Make staged sessions portable without touching files or changing audit clocks."""
import re
from pathlib import Path

from django.conf import settings
from django.db import migrations


def _convert(apps, schema_editor, *, absolute):
    for name in ('IpsoUpload', 'HistoricalIpsoUpload'):
        rows = apps.get_model('ipso', name).objects.using(schema_editor.connection.alias)
        for path, session in rows.order_by().values_list('inbox_path', 'session_id').distinct():
            # A mirrored database may refer to a different machine's inbox root.
            # The original month can predate the final page's received_at.
            relative = '/'.join(Path(path).parts[-3:])
            if (not re.fullmatch(r'[0-9]{4}/(?:0[1-9]|1[0-2])/[a-zA-Z0-9-]+', relative)
                    or Path(relative).name != session):
                raise ValueError(f'Invalid inbox directory for Ipso session {session}')
            target = str(Path(settings.IPSO_INBOX_DIR) / relative) if absolute else relative
            if path != target:
                rows.filter(session_id=session, inbox_path=path).update(inbox_path=target)


def relative_paths(apps, schema_editor):
    _convert(apps, schema_editor, absolute=False)


def absolute_paths(apps, schema_editor):
    _convert(apps, schema_editor, absolute=True)


class Migration(migrations.Migration):
    dependencies = [('ipso', '0010_pending_field_regions')]
    operations = [migrations.RunPython(relative_paths, absolute_paths)]
