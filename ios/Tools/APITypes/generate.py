#!/usr/bin/env python3
"""Writes KredenzKit's API types from backend/openapi.json. Usage: generate.py [--check]

Pydantic writes optional values as `anyOf` with `null`. The Swift generator would turn each into a wrapper
type, so those become ordinary optional properties first. Only schemas are generated: like the web client,
the app has one small request function instead of a method per route.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[2]
target = here.parents[1] / 'KredenzKit/Sources/KredenzKit/API/Types.swift'
# Requests and responses the app uses; everything they refer to follows by itself.
wanted = json.loads((here / 'schemas.json').read_text())


def simplify(value):
    """Removes the null branch and reports whether there was one."""
    if isinstance(value, list):
        return [simplify(item)[0] for item in value], False
    if not isinstance(value, dict):
        return value, False
    nullable = False
    if 'anyOf' in value:
        branches = [item for item in value['anyOf'] if item != {'type': 'null'}]
        nullable = len(branches) < len(value['anyOf'])
        rest = {key: item for key, item in value.items() if key != 'anyOf'}
        branches = [item for number, item in enumerate(branches) if item not in branches[:number]]
        if len(branches) == 1 or all(item.get('type') == 'string' for item in branches):
            value = branches[0] if '$ref' in branches[0] else {**rest, **branches[0]}
        else:
            value = {**rest, 'anyOf': branches}
    result = {}
    for key, item in value.items():
        if key == 'properties':
            optional = set()
            result[key] = {}
            for name, schema in item.items():
                result[key][name], missing = simplify(schema)
                if missing:
                    optional.add(name)
            required = [name for name in value.get('required', []) if name not in optional]
            result.pop('required', None)
            if required:
                result['required'] = required
        elif key == 'required' and 'properties' in value:
            if 'properties' not in result:
                continue
        elif key in ('title', 'default', 'examples', 'enum', 'format', 'pattern'):
            # Lists of values stay open, so a newer server never makes an older app fail. Times stay text,
            # because they go back to the server exactly as they came.
            continue
        else:
            result[key] = simplify(item)[0]
    return result, nullable


def main():
    document = json.loads((root / 'backend/openapi.json').read_text())
    schemas = {name: simplify(schema)[0] for name, schema in document['components']['schemas'].items()}
    missing = [name for name in wanted if name not in schemas]
    if missing:
        sys.exit('Not in backend/openapi.json: ' + ', '.join(missing))
    used, queue = set(), list(wanted)
    while queue:
        name = queue.pop()
        if name in used:
            continue
        used.add(name)
        text = json.dumps(schemas[name])
        queue += [part.split('"')[0] for part in text.split('#/components/schemas/')[1:]]
    small = {'openapi': '3.1.0', 'info': {'title': 'Kredenz', 'version': '1'}, 'paths': {},
             'components': {'schemas': {name: schemas[name] for name in sorted(used)}}}
    environment = {'DEVELOPER_DIR': '/Applications/Xcode.app/Contents/Developer', **os.environ}
    build = ['xcrun', 'swift', 'build', '--package-path', str(here), '-c', 'release', '--product', 'swift-openapi-generator']
    subprocess.run(build, check=True, env=environment, stdout=subprocess.DEVNULL)
    folder = subprocess.run(build + ['--show-bin-path'], check=True, env=environment, capture_output=True, text=True).stdout.strip()
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary)
        (path / 'openapi.json').write_text(json.dumps(small))
        (path / 'config.yaml').write_text('generate: [types]\naccessModifier: public\nnamingStrategy: idiomatic\n')
        subprocess.run([folder + '/swift-openapi-generator', 'generate', str(path / 'openapi.json'),
                        '--config', str(path / 'config.yaml'), '--output-directory', temporary], check=True, capture_output=True)
        text = (path / 'Types+Components+Schemas.swift').read_text()
    if '--check' in sys.argv:
        if not target.exists() or target.read_text() != text:
            sys.exit('Types.swift is out of date. Run ios/Tools/APITypes/generate.py.')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


main()
