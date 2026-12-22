"""Pure Mela field parsing and bounded, non-extracting archive preflight."""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import PurePosixPath
import re
import stat
import struct
from typing import BinaryIO, Callable
from urllib.parse import urlsplit
import zipfile


@dataclass(frozen=True)
class ImportLimits:
    upload_bytes: int = 500 * 1024 * 1024
    expanded_bytes: int = 500 * 1024 * 1024
    entries: int = 2000
    entry_bytes: int = 20 * 1024 * 1024
    image_pixels: int = 20_000_000


class ImportFailure(Exception):
    def __init__(self, code: str, status: int = 422, params: dict | None = None):
        super().__init__(code)
        self.code, self.status, self.params = code, status, params or {}


def limit(name: str, maximum: int):
    raise ImportFailure('IMPORT_LIMIT', 413, {'limit': name, 'maximum': maximum})


def servings(value: object) -> Decimal | None:
    if not isinstance(value, str):
        return None
    pattern = r'(?:(?:serves|für)\s+)?(\d+(?:[.,]\d+)?)\s*(?:portion(?:en|s|\(en\))?|servings?|serving\(s\)|personen|persons?|people)?'
    match = re.fullmatch(pattern, value.strip(), re.IGNORECASE)
    if not match:
        return None
    number = Decimal(match[1].replace(',', '.'))
    return number if 0 < number < Decimal('10000000000') and len(match[1].replace(',', '.').partition('.')[2].rstrip('0')) <= 4 else None


def minutes(value: object) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    source = value.strip().casefold()
    pattern = r'(\d+(?:[.,]\d+)?)\s*(hours?|hrs?|h|stunden?|std\.?|minutes?|minuten?|mins?|min|m)(?=$|[\s,;]|\d)'
    matches = list(re.finditer(pattern, source))
    if not matches or re.sub(pattern, '', source).strip(' ,;'):
        return None
    total = sum((Decimal(match[1].replace(',', '.')) * (60 if match[2].startswith(('h','st')) else 1) for match in matches), Decimal(0))
    return int(total) if total == total.to_integral_value() and 0 <= total <= 2147483647 else None


def safe_url(value: object) -> str | None:
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        return None
    try:
        parts = urlsplit(value.strip())
        if parts.scheme.casefold() in ('http','https') and parts.hostname and not parts.username and not parts.password:
            _ = parts.port
            return value.strip()
    except ValueError:
        pass
    return None


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _constant(value):
    raise ValueError('Non-finite JSON number')


@dataclass
class ParsedRecipe:
    raw: dict
    digest: str
    servings: Decimal | None
    prep_min: int | None
    cook_min: int | None
    total_min: int | None
    source_url: str | None
    warnings: list[str] = field(default_factory=list)


def parse_recipe(data: bytes) -> ParsedRecipe:
    try:
        raw = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_object, parse_constant=_constant)
        if not isinstance(raw, dict):
            raise ValueError('Expected object')
        if any(not isinstance(raw.get(key), str) or not raw[key].strip() for key in ('id','title')):
            raise ImportFailure('INVALID_RECIPE')
        canonical = json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except ImportFailure:
        raise
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        raise ImportFailure('INVALID_JSON') from None
    parsed = ParsedRecipe(raw, hashlib.sha256(canonical).hexdigest(), servings(raw.get('yield')),
                          minutes(raw.get('prepTime')), minutes(raw.get('cookTime')), minutes(raw.get('totalTime')),
                          safe_url(raw.get('link')))
    if parsed.servings is None:
        parsed.warnings.append('UNKNOWN_SERVINGS')
    for source, result in [('prepTime',parsed.prep_min), ('cookTime',parsed.cook_min), ('totalTime',parsed.total_min)]:
        if raw.get(source) and result is None:
            parsed.warnings.append('UNKNOWN_TIME')
    if raw.get('link') and parsed.source_url is None:
        parsed.warnings.append('INVALID_SOURCE_URL')
    if 'categories' in raw and (not isinstance(raw['categories'], list) or not all(isinstance(item,str) for item in raw['categories'])):
        parsed.warnings.append('INVALID_SOURCE_FIELD')
    for key in ['text','ingredients','instructions','notes','nutrition']:
        if key in raw and not isinstance(raw[key], str):
            parsed.warnings.append('INVALID_SOURCE_FIELD')
    return parsed


@dataclass
class Entry:
    index: int
    name: str | None
    source_key: str | None = None
    digest: str | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


def _safe_name(info: zipfile.ZipInfo):
    name = info.orig_filename
    if name != info.filename:
        raise ImportFailure('UNSAFE_ARCHIVE')
    path = PurePosixPath(name)
    if '\\' in name or path.is_absolute() or '..' in path.parts or re.match(r'^[A-Za-z]:', name) or '\x00' in name:
        raise ImportFailure('UNSAFE_ARCHIVE')
    if stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK:
        raise ImportFailure('UNSAFE_ARCHIVE')
    if info.flag_bits & 1:
        raise ImportFailure('ENCRYPTED_ARCHIVE')
    if path.suffix.casefold() in {'.zip','.melarecipes','.tar','.gz','.bz2','.xz','.7z','.rar'}:
        raise ImportFailure('NESTED_ARCHIVE')


def _count_entries(source: BinaryIO, limits: ImportLimits):
    source.seek(0, 2)
    size = source.tell()
    source.seek(max(0, size - 65557))
    tail = source.read()
    offset = tail.rfind(b'PK\x05\x06')
    if offset < 0 or len(tail) < offset + 22:
        raise ImportFailure('INVALID_ARCHIVE')
    _, disk, central_disk, disk_count, count, _, _, comment = struct.unpack_from('<4s4H2LH', tail, offset)
    if disk or central_disk or disk_count != count or offset + 22 + comment != len(tail):
        raise ImportFailure('INVALID_ARCHIVE')
    if count == 65535:
        absolute = max(0, size - 65557) + offset
        source.seek(absolute - 20)
        locator = source.read(20)
        if len(locator) != 20 or locator[:4] != b'PK\x06\x07':
            raise ImportFailure('INVALID_ARCHIVE')
        zip64_position = struct.unpack_from('<Q', locator, 8)[0]
        source.seek(zip64_position)
        record = source.read(56)
        if len(record) != 56 or record[:4] != b'PK\x06\x06':
            raise ImportFailure('INVALID_ARCHIVE')
        count = struct.unpack_from('<Q', record, 32)[0]
    if count > limits.entries:
        limit('entries', limits.entries)
    source.seek(0)


def read_entry(source: BinaryIO, entry: Entry, limits: ImportLimits) -> bytes:
    if entry.name is None:
        source.seek(0)
        return source.read(limits.entry_bytes + 1)
    with zipfile.ZipFile(source) as archive, archive.open(entry.name) as member:
        return member.read(limits.entry_bytes + 1)


def preflight(source: BinaryIO, filename: str, limits: ImportLimits,
              check_recipe: Callable[[ParsedRecipe], list[str]] | None = None) -> list[Entry]:
    source.seek(0, 2)
    if source.tell() > limits.upload_bytes:
        limit('upload_bytes', limits.upload_bytes)
    suffix = PurePosixPath(filename.casefold()).suffix
    if suffix not in ('.melarecipe','.melarecipes'):
        raise ImportFailure('UNSUPPORTED_IMPORT', 415)
    entries: list[Entry] = []
    seen: dict[str, set[str]] = {}
    expanded = 0

    def inspect_entry(entry: Entry, data: bytes):
        nonlocal expanded
        expanded += len(data)
        if len(data) > limits.entry_bytes:
            limit('entry_bytes', limits.entry_bytes)
        if expanded > limits.expanded_bytes:
            limit('expanded_bytes', limits.expanded_bytes)
        if data.startswith((b'PK\x03\x04', b'7z\xbc\xaf\x27\x1c', b'\x1f\x8b')):
            raise ImportFailure('NESTED_ARCHIVE')
        try:
            if entry.name is not None and not entry.name.casefold().endswith('.melarecipe'):
                raise ImportFailure('UNSUPPORTED_ENTRY')
            parsed = parse_recipe(data)
            entry.source_key, entry.digest, entry.warnings = parsed.raw['id'], parsed.digest, parsed.warnings
            if check_recipe:
                entry.warnings += check_recipe(parsed)
            seen.setdefault(entry.source_key,set()).add(entry.digest)
        except ImportFailure as error:
            if error.status == 413:
                raise
            entry.error = error.code
        entries.append(entry)

    if suffix == '.melarecipe':
        source.seek(0)
        inspect_entry(Entry(1,None), source.read(limits.entry_bytes + 1))
    else:
        try:
            _count_entries(source, limits)
            with zipfile.ZipFile(source) as archive:
                infos = archive.infolist()
                if len(infos) > limits.entries:
                    limit('entries', limits.entries)
                names = set()
                for info in infos:
                    _safe_name(info)
                    if info.filename in names:
                        raise ImportFailure('DUPLICATE_ARCHIVE_PATH')
                    names.add(info.filename)
                for index, info in enumerate(infos, 1):
                    if info.is_dir():
                        continue
                    if info.file_size > limits.entry_bytes:
                        limit('entry_bytes', limits.entry_bytes)
                    chunks = bytearray()
                    with archive.open(info) as member:
                        while chunk := member.read(min(65536, limits.entry_bytes + 1 - len(chunks))):
                            chunks.extend(chunk)
                            if len(chunks) > limits.entry_bytes:
                                limit('entry_bytes', limits.entry_bytes)
                            if expanded + len(chunks) > limits.expanded_bytes:
                                limit('expanded_bytes', limits.expanded_bytes)
                    inspect_entry(Entry(index,info.filename), bytes(chunks))
        except (zipfile.BadZipFile, RuntimeError, EOFError, NotImplementedError, OSError, ValueError, struct.error):
            raise ImportFailure('INVALID_ARCHIVE') from None
    for entry in entries:
        if entry.source_key and len(seen.get(entry.source_key,set())) > 1:
            entry.error = 'CONFLICTING_SOURCE_ID'
    return entries
