"""Tree forms expose the stored measured-height flag beside height entry."""
import os
import subprocess
from pathlib import Path
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser

import pytest

from test.test_cartography_browser import live_server  # noqa: F401

from apps.base.models import HarvestPlan, HarvestPlanItem, Sample, Survey, Tree, TreeMark, TreeSample


class Inputs(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fields = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'input':
            self.fields.append(dict(attrs))


@pytest.mark.django_db
@pytest.mark.parametrize('domain', ['survey', 'mark'])
@pytest.mark.parametrize('measured', [None, False, True])
def test_height_checkbox(client, writer_user, parcels, species, domain, measured):
    client.force_login(writer_user)
    parcel = parcels[0]
    values = dict(tree=Tree.objects.create(species=species[0]), parcel=parcel,
                  number=1, d_cm=30, h_m=20, h_measured=bool(measured))
    if domain == 'survey':
        survey = Survey.objects.create(name='Heights')
        sample = Sample.objects.create(survey=survey, date=date(2026, 12, 1))
        row = TreeSample.objects.create(sample=sample, **values)
        url = (f'/api/campionamenti/tree/form/{row.pk}/' if measured is not None
               else f'/api/campionamenti/tree/form/?survey={survey.pk}')
    else:
        plan = HarvestPlan.objects.create(name='Heights', year_start=2026, year_end=2027)
        item = HarvestPlanItem.objects.create(harvest_plan=plan, parcel=parcel, year_planned=2026, state=1)
        row = TreeMark.objects.create(harvest_plan_item=item, date=date(2026, 12, 1), **values)
        url = (f'/api/piano-di-taglio/mark/form/{row.pk}/' if measured is not None
               else f'/api/piano-di-taglio/mark/form/?item={item.pk}')
    response = client.get(url)
    assert response.status_code == 200
    html = response.json()['html']
    fields = [field for field in Inputs(html).fields if field.get('name') == 'h_measured']
    checkboxes = [field for field in fields if field.get('type') == 'checkbox']
    assert len(checkboxes) == 1
    assert checkboxes[0]['id'] == 'tf-h-measured'
    assert ('checked' in checkboxes[0]) == bool(measured)
    assert [field.get('value') for field in fields if field.get('type') == 'hidden'] == ['']
    assert 'Alt. misurata' in html


@pytest.mark.skipif(not os.environ.get('ABIES_PLAYWRIGHT_MODULE'), reason='requires Playwright and Chromium')
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize('width', [1280, 390])
def test_survey_height_checkbox(live_server, client, writer_user, parcels, species, settings, width):
    survey = Survey.objects.create(name='Survey heights')
    sample = Sample.objects.create(survey=survey, date=date(2026, 12, 1))
    for number, coppice in [(1, False), (2, True)]:
        TreeSample.objects.create(sample=sample, parcel=parcels[0],
            tree=Tree.objects.create(species=species[0], coppice=coppice),
            number=number, shoot=int(coppice), d_cm=30, h_m=20, h_measured=True,
            pressler_coeff=Decimal('.75') if coppice else Decimal('.45'))
    client.force_login(writer_user)
    result = subprocess.run(['node', str(Path(__file__).with_name('js') / 'survey-height-form.cjs')],
        env={**os.environ, 'TEST_URL':live_server.url, 'TEST_WIDTH':str(width),
             'TEST_SURVEY':str(survey.pk),
             'TEST_SESSION':client.cookies[settings.SESSION_COOKIE_NAME].value},
        capture_output=True, text=True, timeout=80)
    assert result.returncode == 0, result.stdout + result.stderr
    assert list(TreeSample.objects.filter(sample=sample).order_by('number')
                .values_list('h_measured', flat=True)) == [True, False]
    assert TreeSample.objects.get(sample=sample, number=2).pressler_coeff == Decimal('.75')
