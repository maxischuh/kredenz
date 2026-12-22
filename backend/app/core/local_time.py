"""Resolve household wall times without guessing through DST gaps or folds."""
from datetime import datetime, timezone
import re
from zoneinfo import ZoneInfo


def local_time_options(value: str, timezone_name: str) -> list[str]:
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?', value):
        raise ValueError('Use a complete local time without an offset')
    local = datetime.fromisoformat(value)
    zone = ZoneInfo(timezone_name)
    choices = {}
    for fold in (0, 1):
        candidate = local.replace(tzinfo=zone, fold=fold)
        instant = candidate.astimezone(timezone.utc)
        if instant.astimezone(zone).replace(tzinfo=None) == local:
            choices[instant] = candidate.isoformat()
    return [choices[instant] for instant in sorted(choices)]
