"""Read-only Controllo table and selected operation details."""
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_GET

from apps.base.audit import tree_text
from apps.base.digests import serve_digest
from apps.base.models import HarvestPlanItem, Region, Survey
from config import strings as S
from config.constants import COLUMNS, DIGEST_AUDIT_RECENT, ROW_ID, ROWS


@login_required
def data_view(request):
    """Load the full history only on explicit request."""
    return serve_digest(request, 'audit' if request.GET.get('all') == '1' else DIGEST_AUDIT_RECENT)


_TREE_EVENTS = {
    'base.harvestplanitem': (HarvestPlanItem, 'mark_changes'),
    'base.survey': (Survey, 'sample_changes'),
    'base.region': (Region, 'sample_changes'),
}


@login_required
@require_GET
@never_cache
@gzip_page
def details_view(request, identity):
    """Only frozen tree fields are eligible for display, even for administrators."""
    label, _, pk = identity.partition(':')
    if label not in _TREE_EVENTS or not pk.isascii() or not pk.isdigit() or len(pk) > 18:
        raise Http404
    model, field = _TREE_EVENTS[label]
    entry = get_object_or_404(model.history.only(field, 'audit_context'), history_id=int(pk))
    info = (entry.audit_context or {}).get('trees', {})
    rows = [[change['row_id'], tree_text(change, 'before', detail=True), tree_text(change, 'after', detail=True)]
            for change in getattr(entry, field) or []]
    for visit in info.get('visits', []):
        text = f"{S.TABLE_SAMPLE}: {visit['date']}"
        if visit['area']:
            text += f" · {S.COL_AREA_NUM} {visit['area']}"
        rows.append([f"visit-{visit['id']}", text, ''])
    if not rows:
        raise Http404
    return JsonResponse({COLUMNS: [ROW_ID, S.COL_OLD_VALUE, S.COL_NEW_VALUE], ROWS: rows})
