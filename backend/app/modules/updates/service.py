"""Find the newest release and pass the wish to install it to the updater, which alone may control Docker."""
import json
import re
import urllib.request

from app.core.errors import fail

VERSION = re.compile(r'v(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)')


def order(version: str):
    """Sort key for versions. A beta comes before its release, as in update.sh."""
    number, _, stage = version.partition('-')
    parts = [(0, int(part), '') if part.isdecimal() else (1, 0, part) for part in stage.split('.')]
    return [int(part) for part in number.split('.')], not stage, parts


def newest(current: str, releases: list[dict]) -> tuple[str, str | None]:
    """The version update.sh would install, and the page about it. Betas only for those who already run one."""
    best, page = current, None
    for release in releases:
        found = VERSION.fullmatch(str(release.get('tag_name')))
        if not found or ('-' in found[1] and '-' not in current):
            continue
        if order(found[1]) > order(best):
            best, page = found[1], release.get('html_url')
    return best, page if str(page).startswith('https://') else None


def _json(url: str, timeout: float, method='GET'):
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=timeout) as response:
        return json.load(response)


def check(settings, current: str) -> tuple[str, str | None]:
    try:
        return newest(current, _json(settings.releases_url, 15))
    except (OSError, ValueError, AttributeError, TypeError):
        fail(502, 'UPDATE_CHECK_FAILED', 'The newest release could not be found.')


def progress(settings) -> tuple[str, str] | None:
    """What the updater is doing, or None where this installation has none."""
    return _ask(settings, 'GET') if settings.updater_url else None


def start(settings) -> tuple[str, str]:
    answer = _ask(settings, 'POST') if settings.updater_url else None
    if answer is None:
        fail(409, 'UPDATER_MISSING', 'Kredenz cannot update itself here. Run update.sh on the server.')
    return answer


def _ask(settings, method):
    try:
        answer = _json(settings.updater_url, 10, method)
        return answer['state'], answer['output']
    except (OSError, ValueError, KeyError, TypeError):
        return None
