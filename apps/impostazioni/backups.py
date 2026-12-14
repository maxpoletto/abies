"""Admin-only backup inventory and OneDrive setup."""
from datetime import datetime, timedelta, timezone
import re
from uuid import UUID

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.decorators.debug import sensitive_variables

from apps.base.auth import require_admin
from apps.base.backup_cloud import BackupStore
from apps.base.backups import isoformat_z, iter_backup_archives, parse_archive
from apps.base.models import Role, User
from apps.base.onedrive import DriveError, OneDrive
from apps.base.responses import parse_json_body, validation_error
from config import strings as S
from config.constants import MESSAGE, VERSION

CONFIG_FIELDS = ('tenant', 'client_id', 'drive_id', 'app_folder', 'path', 'frequency')


@sensitive_variables()
def inventory(store):
    state = store.read()
    archives = iter_backup_archives(settings.BACKUP_DIR, store.instance)
    latest = next((a.created_at for a in reversed(archives) if a.reason == 'scheduled'), None)
    local = {a.path.name: a.size for a in archives}
    remote = state.get('remote', {})
    rows = []
    for name in local.keys() | remote.keys():
        parsed = parse_archive(name, store.instance)
        if parsed:
            created, reason = parsed
            copy = remote.get(name, {})
            rows.append({'created_at': isoformat_z(created), 'reason': reason,
                         'local_bytes': local.get(name), 'remote_bytes': copy.get('size'),
                         'verified': bool(copy.get('sha256'))})
    config = {}
    error = state.get('error')
    if 'credentials' in state:
        try:
            config = store.credentials(state)
        except DriveError:
            error = 'key'
    return {
        **{field: config.get(field) for field in ('client_id', 'tenant', 'drive_id', 'app_folder')},
        VERSION: state[VERSION], 'connected': 'credentials' in state,
        'error': S.BACKUP_ERRORS.get(error),
        'overdue': bool(local) and (latest is None or datetime.now(timezone.utc) - latest > timedelta(hours=36)),
        'frequency': state.get('frequency'),
        'path': state.get('path', ''), 'checked_at': state.get('checked_at'),
        'sent': state.get('sent', 0),
        'verified': sum(r['verified'] for r in rows),
        'archives': sorted(rows, key=lambda r: (r['created_at'], r['reason']), reverse=True),
    }


@sensitive_variables()
def _config(body, store, state):
    config = {key: body.get(key, '') for key in (*CONFIG_FIELDS, 'client_secret')}
    if type(config['app_folder']) is not bool or config['frequency'] not in ('nightly', 'weekly'):
        return None
    for key, value in config.items():
        if key == 'app_folder':
            continue
        if not isinstance(value, str) or len(value) > 4096:
            return None
        config[key] = value.strip()
    try:
        UUID(config['client_id'])
    except ValueError:
        return None
    tenant = config['tenant']
    if not re.fullmatch(r'[a-zA-Z0-9-]{1,63}(?:\.[a-zA-Z0-9-]{1,63})+', tenant):
        try:
            UUID(tenant)
        except ValueError:
            return None
    if not re.fullmatch(r'[A-Za-z0-9!_-]{1,255}', config['drive_id']):
        return None
    path = config['path'] = config['path'].strip('/')
    if path and (len(path) > 400 or any(
            part in ('', '.', '..') or part != part.strip() or re.search(r'[\x00-\x1f"*:<>?\\|]', part)
            for part in path.split('/'))):
        return None
    if not config['client_secret']:
        if 'credentials' not in state:
            return None
        saved = store.credentials(state)
        if any(config[k] != saved[k] for k in ('tenant', 'client_id')):
            return None
        config['client_secret'] = saved['client_secret']
    return config


@login_required
@require_admin
@never_cache
@require_http_methods(['GET', 'POST'])
@sensitive_variables()
def backups(request):
    store = BackupStore(settings.DATA_DIR, settings.ABIES_INSTANCE, settings.SECRET_KEY)
    try:
        if request.method == 'GET':
            return JsonResponse(inventory(store))
        body, error = parse_json_body(request)
        if error:
            return error
        state = store.read()
        version = body.get(VERSION)
        if type(version) is not int or version != state[VERSION]:
            raise DriveError('stale')
        action = body.get('action')
        if action == 'disconnect':
            config = None
        elif action in ('test', 'save'):
            config = _config(body, store, state)
            if not config:
                return validation_error([S.BACKUP_SETTINGS_INVALID])
            config['folder'] = OneDrive(config).check_folder()
            if action == 'test':
                return JsonResponse({MESSAGE: S.BACKUP_TEST_OK})
        else:
            return validation_error([S.BACKUP_SETTINGS_INVALID])
        if not User.objects.filter(pk=request.user.pk, role=Role.ADMIN, is_active=True).exists():
            return JsonResponse({MESSAGE: S.ERR_FORBIDDEN}, status=403)
        store.connect(config, version)
        return JsonResponse({**inventory(store), MESSAGE: S.BACKUP_SAVED if config else S.BACKUP_DISCONNECTED})
    except DriveError as exc:
        code = str(exc)
        return JsonResponse({MESSAGE: S.BACKUP_ERRORS[code]}, status=409 if code in ('busy', 'stale') else 502)
    except (OSError, ValueError):
        return JsonResponse({MESSAGE: S.BACKUP_ERRORS['storage']}, status=503)
