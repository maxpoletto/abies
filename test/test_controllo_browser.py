"""Controllo downloads only the requested history and operation details."""
import os
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from apps.base.models import Crew, Survey
from apps.base.tree_history import record
from test.test_cartography_browser import live_server  # noqa: F401


@pytest.mark.skipif(not os.environ.get('ABIES_PLAYWRIGHT_MODULE'), reason='requires Playwright and Chromium')
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('width', [1280, 390])
def test_audit_range_and_details(live_server, client, reader_user, settings, width):
    old = Crew.objects.create(name='Rovere storico')
    old.history.update(history_date=timezone.now() - timedelta(days=100))
    survey = Survey.objects.create(name='Rovere recente')
    record(survey, reader_user, [
        {'row_id': i, 'number': i, 'before': {'operator': 'Prima'}, 'after': {'operator': 'Dopo'}}
        for i in range(1, 9)
    ])
    client.force_login(reader_user)
    result = subprocess.run(['node', str(Path(__file__).with_name('js') / 'controllo.cjs')],
                            env={**os.environ, 'TEST_URL': live_server.url, 'TEST_WIDTH': str(width),
                                 'TEST_SESSION': client.cookies[settings.SESSION_COOKIE_NAME].value},
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
