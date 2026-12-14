"""Admin-only backup settings in Chromium, with Microsoft requests stubbed."""
import os
from pathlib import Path
import subprocess

import pytest

from test.test_backups import installation, _archive  # noqa: F401
from test.test_cartography_browser import live_server  # noqa: F401


@pytest.mark.skipif(not os.environ.get('ABIES_PLAYWRIGHT_MODULE'), reason='requires Playwright and Chromium')
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('width', [1280, 390])
def test_backup_settings(live_server, client, admin_user, installation, monkeypatch, width):
    from apps.base.onedrive import OneDrive
    monkeypatch.setattr(OneDrive, 'check_folder', lambda self: 'target')
    _archive(installation, '20261212').write_bytes(b'x' * 1024)
    _archive(installation, '20261213', 'predeploy')
    client.force_login(admin_user)
    result = subprocess.run(['node', str(Path(__file__).with_name('js') / 'backups.cjs')],
                            env={**os.environ, 'TEST_URL': live_server.url, 'TEST_WIDTH': str(width),
                                 'TEST_SESSION': client.cookies[installation.SESSION_COOKIE_NAME].value},
                            capture_output=True, text=True, timeout=50)
    assert result.returncode == 0, result.stdout + result.stderr
