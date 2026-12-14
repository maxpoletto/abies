"""Archive inventory and retention shared by the nightly job and Settings."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import stat

RECENT_RETENTION = timedelta(days=7)
WEEKLY_RETENTION = timedelta(days=31)
MONTHLY_RETENTION = timedelta(days=365)
BACKUP_RE = re.compile(
    r'abies-(?P<instance>[A-Za-z0-9_.-]+?)-'
    r'(?P<ts>\d{8}T\d{6}Z)'
    r'(?:-(?P<reason>[A-Za-z0-9_.-]+))?\.tar\.gz'
)


@dataclass(frozen=True)
class BackupArchive:
    path: Path
    created_at: datetime
    reason: str
    size: int


def parse_archive(name, instance):
    match = BACKUP_RE.fullmatch(name)
    if not match or match['instance'] != instance:
        return None
    try:
        created = datetime.strptime(match['ts'], '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return created, match['reason'] or 'scheduled'


def iter_backup_archives(backup_dir: Path, instance: str) -> list[BackupArchive]:
    archives = []
    if not backup_dir.exists():
        return archives
    for path in backup_dir.iterdir():
        parsed = parse_archive(path.name, instance)
        if not parsed:
            continue
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue  # Pruned during a read-only inventory.
        if stat.S_ISREG(info.st_mode):
            archives.append(BackupArchive(path, *parsed, info.st_size))
    return sorted(archives, key=lambda item: item.created_at)


def prune_backups(archives, now):
    """Keep the last available scheduled archive of each UTC period.

    Weeks run Sunday through Saturday. Pick from the whole period so that a
    missed Saturday still leaves a usable weekly and repeated pruning is stable.
    """
    keep = set()
    periods = {}
    for archive in archives:
        age = now - archive.created_at
        if age >= MONTHLY_RETENTION:
            continue
        day = archive.created_at.date()
        if age < RECENT_RETENTION:
            keep.add(archive)
        # Prefer a scheduled snapshot to a deployment snapshot in the same
        # period. Only use a deployment as fallback when no nightly ran.
        keys = [('month', day.year, day.month)]
        if age < WEEKLY_RETENTION:
            keys.append(('week', day + timedelta(days=(5 - day.weekday()) % 7)))
        for key in keys:
            previous = periods.get(key)
            if previous is None or archive.reason == 'scheduled' or previous.reason != 'scheduled':
                periods[key] = archive
    keep.update(periods.values())
    expired = set(archives) - keep
    for archive in expired:
        archive.path.unlink(missing_ok=True)
    return len(expired)


def isoformat_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
