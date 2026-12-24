"""Read the recipe a web page describes in schema.org data. Pure, without network or database.

Recipe sites publish this data for search engines, as JSON-LD or as attributes in the page
(microdata). It is mapped to the source fields of a Mela recipe, so everything after the
import treats both alike. Nothing is guessed from the visible page.
"""
import html
from html.parser import HTMLParser
import json
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from app.modules.imports.parser import ImportFailure, safe_url, servings

BLOCKS = {'br', 'p', 'li', 'ol', 'ul', 'div', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
VALUE_ATTRIBUTE = {'img': 'src', 'source': 'src', 'a': 'href', 'link': 'href', 'time': 'datetime', 'data': 'value', 'meter': 'value'}
TRACKING = re.compile(r'(?:utm_\w+|fbclid|gclid|msclkid|igshid|mc_[ce]id|_ga)', re.I)


class _Page(HTMLParser):
    """Collect JSON-LD scripts and microdata items of one page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.language, self.scripts, self.items = '', [], []
        self.script = None
        # Open elements as (tag, item started here, (owner, property, text) captured here).
        self.stack = []

    def handle_starttag(self, tag, attributes):
        attrs = {key: value or '' for key, value in reversed(attributes)}
        if tag == 'html':
            self.language = attrs.get('lang', '')
        if tag == 'script':
            self.script = [] if attrs.get('type', '').partition(';')[0].strip().casefold() == 'application/ld+json' else None
        if tag in BLOCKS:
            self._text('\n')
        owner = next((item for _, item, _ in reversed(self.stack) if item is not None), None)
        names = attrs.get('itemprop', '').split()
        item = capture = None
        if 'itemscope' in attrs:
            item = {'@type': [value.rstrip('/').rpartition('/')[2] for value in attrs.get('itemtype', '').split()]}
            self.items.append(item)
            value = item
        elif 'content' in attrs:
            value = attrs['content']
        else:
            value = attrs.get(VALUE_ATTRIBUTE.get(tag, ''))
        if owner is not None and names:
            if value is None and tag not in VOID:
                capture = (owner, names, [])
            for name in names if value is not None else ():
                owner.setdefault(name, []).append(value)
        if tag not in VOID:
            self.stack.append((tag, item, capture))

    def handle_endtag(self, tag):
        if tag == 'script' and self.script is not None:
            self.scripts.append(''.join(self.script))
            self.script = None
        if tag in BLOCKS:
            self._text('\n')
        if any(entry[0] == tag for entry in self.stack):
            while True:
                name, _, capture = self.stack.pop()
                if capture:
                    owner, names, text = capture
                    for key in names:
                        owner.setdefault(key, []).append(''.join(text))
                if name == tag:
                    break

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        elif not self.stack or self.stack[-1][0] not in ('script', 'style'):
            self._text(re.sub(r'\s+', ' ', data))

    def _text(self, value):
        for _, _, capture in self.stack:
            if capture:
                capture[2].append(value)


def _decode(body: bytes, content_type: str) -> str:
    declared = re.search(r'charset\s*=\s*["\']?([\w-]+)', content_type, re.I)
    if declared is None:
        inside = re.search(rb'charset\s*=\s*["\']?([\w-]+)', body[:4096], re.I)
        declared = re.search(r'(.+)', inside[1].decode('ascii', 'ignore')) if inside else None
    try:
        return body.decode('utf-8-sig' if declared is None else declared[1], 'replace')
    except LookupError:
        return body.decode('utf-8', 'replace')


def _list(value) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _is(node, name: str) -> bool:
    return isinstance(node, dict) and any(isinstance(kind, str) and re.split(r'[/:#]', kind)[-1].casefold() == name for kind in _list(node.get('@type')))


def _lines(value) -> list[str]:
    """Plain text lines of a value that may contain (escaped) HTML."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return []
    value = html.unescape(value)
    value = re.sub(r'</?(?:' + '|'.join(sorted(BLOCKS)) + r')\b[^>]*>', '\n', value, flags=re.I)
    value = html.unescape(re.sub(r'</?[a-z][^>]*>', '', value, flags=re.I))
    # The database takes neither NUL nor halves of a surrogate pair.
    value = value.replace('\x00', '').encode('utf-8', 'ignore').decode()
    lines = (' '.join(line.split()) for line in value.splitlines())
    # A leading # would read as a group heading.
    return [line for line in (line.lstrip('# ') for line in lines) if line]


def _text(value) -> str:
    return next((text for item in _list(value) if (text := ' '.join(_lines(item)))), '')


def _candidates(page: _Page):
    for script in page.scripts:
        # Some sites wrap the data in comments or end it with a semicolon.
        source = re.sub(r'^\s*(?:<!--|(?://)?\s*<!\[CDATA\[)|(?:-->|(?://)?\s*\]\]>)\s*$', '', script).strip().rstrip(';')
        try:
            pending = [json.loads(source, strict=False)]
        except (ValueError, RecursionError):
            continue
        while pending:
            node = pending.pop(0)
            if isinstance(node, dict):
                if _is(node, 'recipe'):
                    yield node
                pending += [value for value in node.values() if isinstance(value, (dict, list))]
            elif isinstance(node, list):
                pending += [value for value in node if isinstance(value, (dict, list))]
    yield from (item for item in page.items if _is(item, 'recipe'))


def _ingredients(node) -> list[str]:
    values = _list(node.get('recipeIngredient')) or _list(node.get('ingredients'))
    return [text for value in values for text in (_lines(value) if len(values) == 1 else [_text(value)]) if text]


def _steps(value, depth: int = 0) -> list[str]:
    if depth > 5:
        return []
    lines = []
    for item in _list(value):
        if not isinstance(item, dict):
            lines += _lines(item)
            continue
        inner = _steps(item.get('itemListElement') or item.get('steps'), depth + 1)
        name = _text(item.get('name'))
        if inner:
            # Sections keep their heading in the notation the library already groups by.
            lines += (['# ' + name] if name and _is(item, 'howtosection') else []) + inner
        else:
            lines += [line for text in _list(item.get('text')) for line in _lines(text)] or ([name] if name else [])
    return lines


def _yield(node) -> str:
    texts = []
    for value in _list(node.get('recipeYield')) or _list(node.get('yield')):
        if isinstance(value, dict):
            value = f"{_text(value.get('value'))} {_text(value.get('unitText'))}"
        if text := _text(value):
            texts.append(text)
    # ["12", "12 cookies"] means cookies, so a bare number counts only on its own.
    texts = [text for text in texts if not re.fullmatch(r'[\d.,\s]+', text)] or texts
    return next((text for text in texts if servings(text) is not None), texts[0] if texts else '')


def _time(value) -> str:
    text = _text(value)
    match = re.fullmatch(r'P(?:0+Y)?(?:0+M)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+(?:\.\d+)?S)?)?', text, re.I)
    if match is None:
        return text
    days, hours, minutes = (int(part or 0) for part in match.groups())
    total = days * 1440 + hours * 60 + minutes
    return f'{total} min' if total else ''


def _nutrition(node, german: bool) -> str:
    """Google and schema.org define these values per serving; an explicit 100 g basis is kept as such."""
    source = next((item for item in _list(node.get('nutrition')) if isinstance(item, dict)), {})
    parts = []
    for key, units, label in (
        ('calories', r'(?:k?cal|kilocalories|calories|kalorien)', 'kcal'),
        ('proteinContent', r'(?:g|grams?|gramm)', 'g Protein' if german else 'g protein'),
        ('fiberContent', r'(?:g|grams?|gramm)', 'g Ballaststoffe' if german else 'g fibre'),
        ('carbohydrateContent', r'(?:g|grams?|gramm)', 'g Kohlenhydrate' if german else 'g carbohydrates'),
        ('fatContent', r'(?:g|grams?|gramm)', 'g Fett' if german else 'g fat')):
        text = _text(source.get(key))
        match = re.fullmatch(r'(\d+(?:[.,]\d+)?)', text) or re.search(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*' + units + r'\b', text, re.I)
        if match is None:
            continue
        number = match[1]
        if re.fullmatch(r'\d{1,3}[.,]\d{3}', number):
            # "1,200 kcal" is a thousands separator; the same form in grams is ambiguous.
            if key != 'calories':
                continue
            number = re.sub(r'[.,]', '', number)
        parts.append(f'{number} {label}')
    if not parts:
        return ''
    basis = re.search(r'\b100\s*(g|ml)\b', _text(source.get('servingSize')), re.I)
    prefix = f"{'Pro' if german else 'Per'} 100 {basis[1].lower()}" if basis else 'Pro Portion' if german else 'Per serving'
    return prefix + ': ' + ', '.join(parts)


def _images(value, base: str) -> list[str]:
    found = []
    for item in _list(value):
        if isinstance(item, dict):
            item = next((url for key in ('url', 'contentUrl', '@id') for url in _list(item.get(key)) if isinstance(url, str)), None)
        if isinstance(item, str) and item.strip():
            try:
                url = safe_url(urljoin(base, html.unescape(item.strip())))
            except ValueError:
                continue
            if url and url not in found:
                found.append(url)
    return found


def address_key(url: str) -> str:
    """Identify a page regardless of scheme, www, tracking parameters and fragment."""
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.fullmatch(key)]
    return (parts.hostname or '').removeprefix('www.') + (parts.path.rstrip('/') or '/') + ('?' + urlencode(query) if query else '')


def clean_address(url: str) -> str:
    parts = urlsplit(url)
    query = '&'.join(part for part in parts.query.split('&') if not TRACKING.fullmatch(part.partition('=')[0]))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ''))


def read_page(body: bytes, content_type: str, url: str) -> tuple[dict, list[str]]:
    """Return the recipe in Mela's source fields and the addresses of its photos, best first."""
    page = _Page()
    page.feed(_decode(body, content_type))
    page.close()
    for node in _candidates(page):
        title, ingredients = _text(node.get('name')) or _text(node.get('headline')), _ingredients(node)
        if not title or not ingredients:
            continue
        german = (_text(node.get('inLanguage')) or page.language).casefold().startswith('de')
        categories = [part.strip() for key in ('recipeCategory', 'recipeCuisine') for value in _list(node.get(key)) for part in _text(value).split(',')]
        raw = {'id': address_key(url), 'title': title, 'text': _text(node.get('description')),
               'categories': list(dict.fromkeys(part for part in categories if part))[:10], 'yield': _yield(node),
               'prepTime': _time(node.get('prepTime')), 'cookTime': _time(node.get('cookTime')), 'totalTime': _time(node.get('totalTime')),
               'ingredients': '\n'.join(ingredients), 'instructions': '\n'.join(_steps(node.get('recipeInstructions'))),
               'nutrition': _nutrition(node, german), 'link': clean_address(url)}
        return {key: value for key, value in raw.items() if value}, _images(node.get('image'), url)
    raise ImportFailure('RECIPE_NOT_FOUND')
