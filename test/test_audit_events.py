"""Stored identity, display labels and audit freshness across workflows."""
from apps.base.models import SiteSettings
from config import strings as S
from test.audit import changes, read_log, submit
from test.test_piano_di_taglio_views import writer_client


def test_defaults_do_not_create_settings_events(writer_client, settings):
    before = read_log(writer_client)
    for page in ('diameter-classes', 'landing-page'):
        assert writer_client.get(f'/api/impostazioni/{page}/data/').status_code == 200
    assert not SiteSettings.objects.exists()
    assert read_log(writer_client) == before
    submit(writer_client, '/api/impostazioni/diameter-classes/save/', diameter_class_mode='shifted_up')
    [event] = changes(writer_client, before, settings)
    assert event[S.COL_TABLE] == S.TABLE_SITE_SETTINGS
