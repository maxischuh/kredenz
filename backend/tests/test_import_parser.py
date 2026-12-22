from dataclasses import replace
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
import stat
import struct
import zipfile

import pytest
from app.modules.imports.parser import ImportFailure, ImportLimits, parse_recipe, preflight, servings, minutes

FIXTURE = Path(__file__).resolve().parents[2] / 'tests/fixtures/example.melarecipe'


def archive(items):
    stream = BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as output:
        for name, value in items:
            output.writestr(name, value)
    stream.seek(0)
    return stream


def test_original_german_fields_and_canonical_digest_are_ui_independent():
    original = FIXTURE.read_bytes()
    parsed = parse_recipe(original)
    assert parse_recipe(b"\xef\xbb\xbf" + original).digest == parsed.digest
    assert parsed.servings == Decimal('4')
    assert parsed.total_min == 30
    assert parsed.raw['ingredients'] == '200 g rote Linsen\n600 ml Wasser'
    raw = json.loads(original)
    reordered = json.dumps(dict(reversed(list(raw.items())))).encode()
    assert parse_recipe(reordered).digest == parsed.digest
    raw['title'] = 'Another title'
    assert parse_recipe(json.dumps(raw).encode()).digest != parsed.digest
    raw['unknown_future_field'] = {'preserved':True}
    assert parse_recipe(json.dumps(raw).encode()).raw['unknown_future_field'] == {'preserved':True}


@pytest.mark.parametrize('value,expected', [('4 Portionen','4'),('Serves 1.5','1.5'),('1,5 Personen','1.5'),('1 Blech',None),('2–4',None),('0',None),('4','4'),('1,00000 Portionen','1'),('1.'+'0'*30+'1',None)])
def test_servings_require_unambiguous_yield(value, expected):
    assert servings(value) == (Decimal(expected) if expected is not None else None)


@pytest.mark.parametrize('value,expected',[('1 h 20 min',80),('1,5 Stunden',90),('30 minutes',30),('0 min',0),('about 20 min',None),('1:30',None),('1 Std.',60),('1h20min',80)])
def test_explicit_times(value, expected):
    assert minutes(value) == expected


def test_partial_archive_and_conflicting_source_ids():
    original = FIXTURE.read_bytes()
    results = preflight(archive([('valid.melarecipe',original),('broken.melarecipe',b'{broken')]), 'sample.melarecipes', ImportLimits())
    assert [entry.error for entry in results] == [None,'INVALID_JSON']
    changed = json.loads(original); changed['title'] = 'Different title'
    conflicts = preflight(archive([('one.melarecipe',original),('two.melarecipe',json.dumps(changed))]), 'sample.melarecipes', ImportLimits())
    assert [entry.error for entry in conflicts] == ['CONFLICTING_SOURCE_ID'] * 2


@pytest.mark.parametrize('name', ['../escape.melarecipe','/absolute.melarecipe','a/../../escape.melarecipe','C:/drive.melarecipe','a\\escape.melarecipe'])
def test_rejects_archive_paths(name):
    with pytest.raises(ImportFailure, match='UNSAFE_ARCHIVE'):
        preflight(archive([(name,FIXTURE.read_bytes())]), 'unsafe.melarecipes', ImportLimits())


def test_symlinks_nested_archives_and_actual_expansion_limits():
    symbolic = zipfile.ZipInfo('link.melarecipe')
    symbolic.create_system = 3
    symbolic.external_attr = (stat.S_IFLNK | 0o777) << 16
    with pytest.raises(ImportFailure,match='UNSAFE_ARCHIVE'):
        preflight(archive([(symbolic,b'outside')]),'sample.melarecipes',ImportLimits())
    with pytest.raises(ImportFailure,match='NESTED_ARCHIVE'):
        preflight(archive([('nested.melarecipe',b'PK\x03\x04fake')]),'sample.melarecipes',ImportLimits())
    limits = replace(ImportLimits(), expanded_bytes=10)
    with pytest.raises(ImportFailure) as failure:
        preflight(archive([('large.melarecipe',b'a'*100)]),'sample.melarecipes',limits)
    assert failure.value.status == 413
    assert failure.value.params == {'limit':'expanded_bytes','maximum':10}
    with pytest.raises(ImportFailure):
        preflight(archive([('one.melarecipe',b'{}'),('two.melarecipe',b'{}')]),'sample.melarecipes',replace(ImportLimits(),entries=1))


@pytest.mark.parametrize('raw',[b'[]',b'null',b'{"id":"a","title":""}',b'{"id":"a","id":"b","title":"X"}',b'{"id":"a","title":"X","x":NaN}',b'\xff'])
def test_invalid_objects_do_not_escape_as_raw_errors(raw):
    with pytest.raises(ImportFailure):
        parse_recipe(raw)



def test_rejects_encryption_and_malformed_zip64_before_entry_reads():
    data = bytearray(archive([('one.melarecipe', FIXTURE.read_bytes())]).getvalue())
    local = data.find(b'PK\x03\x04'); central = data.find(b'PK\x01\x02')
    struct.pack_into('<H', data, local + 6, 1)
    struct.pack_into('<H', data, central + 8, 1)
    with pytest.raises(ImportFailure, match='ENCRYPTED_ARCHIVE'):
        preflight(BytesIO(data), 'encrypted.melarecipes', ImportLimits())
    empty = bytearray(archive([]).getvalue())
    struct.pack_into('<HH', empty, 8, 65535, 65535)
    with pytest.raises(ImportFailure, match='INVALID_ARCHIVE'):
        preflight(BytesIO(empty), 'malformed.melarecipes', ImportLimits())
