"""Prepare recipes for an agent and check its answers. Reads and writes local files only.

    python -m app.modules.imports.recipe_tool prepare Rezepte.melarecipes work/
    python -m app.modules.imports.recipe_tool check work/
"""
import argparse
from collections import Counter, defaultdict
import json
from decimal import Decimal
from pathlib import Path
import re
import sys

from pydantic import ValidationError

from app.modules.imports.parser import ImportFailure, ImportLimits, parse_recipe, preflight, read_entry
from app.modules.imports.recipe_format import FORMAT, VERSION, FormatError, ProductEstimate, RecipeEntry, problems, read_entries, read_products
from app.modules.nutrition.estimates import grams, weights_of
from app.modules.nutrition.ingredients import alias_key, source_lines

MEASURE = re.compile(r'\s*(\d+(?:[.,]\d+)?)\s*(kg|g|ml|l)\b(?!\s*[-–+])', re.IGNORECASE)
SOURCE_FIELDS = ('text', 'yield', 'prepTime', 'cookTime', 'totalTime', 'instructions', 'notes', 'link', 'categories')


def prepare(export: Path, folder: Path, size: int) -> int:
    """Split a Mela export into small image-free batches that an agent can read."""
    recipes = []
    with export.open('rb') as source:
        for entry in preflight(source, export.name, ImportLimits()):
            if entry.error:
                print(f'Entry {entry.index} skipped: {entry.error}')
                continue
            raw = parse_recipe(read_entry(source, entry, ImportLimits())).raw
            lines = raw.get('ingredients') if isinstance(raw.get('ingredients'), str) else ''
            recipes.append({'id': raw['id'], 'title': raw['title'], **{key: raw[key] for key in SOURCE_FIELDS if raw.get(key)},
                            'ingredient_text': lines, 'ingredient_lines': [line for _, line in source_lines(lines)]})
    target = folder/'input'
    target.mkdir(parents=True, exist_ok=True)
    (folder/'output').mkdir(exist_ok=True)
    # Never touch earlier batches: finished output files refer to them.
    if any(target.iterdir()):
        print(f'{target} already contains batches. Use a new folder.')
        return 1
    recipes.sort(key=lambda item: item['title'].casefold())
    for number, start in enumerate(range(0, len(recipes), size), 1):
        (target/f'batch-{number:03}.json').write_text(json.dumps({'recipes': recipes[start:start+size]}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(recipes)} recipes in {(len(recipes)+size-1)//size} batches: {target}')
    return 0


def misread(item) -> bool:
    """The line starts with a plain weight or volume that disagrees with the amount given."""
    match = MEASURE.match(item.line)
    if not match or item.amount is None or item.to_taste or item.unit not in ('g', 'ml'):
        return False
    printed = Decimal(match[1].replace(',', '.'))*(1000 if match[2].lower() in ('kg', 'l') else 1)
    return printed != item.amount


def products_of(folder: Path, errors: list) -> dict:
    """Estimates from products.json and from any answer file; one product has one set of values."""
    found = {}
    for path in [folder/'products.json', *sorted((folder/'output').glob('*.json'))]:
        if not path.exists():
            continue
        try:
            raw = read_products(path.read_bytes())
        except (FormatError, ValueError):
            errors.append(f'{path.name}: INVALID_PRODUCTS')
            continue
        for index, item in enumerate(raw, 1):
            try:
                product = ProductEstimate.model_validate(item)
            except ValidationError as error:
                errors.extend(f'{path.name} product #{index}: {problem}' for problem in problems(error))
                continue
            key = alias_key(product.name)
            if found.setdefault(key, product) != product:
                errors.append(f'{path.name}: two different estimates for {product.name!r}')
    return found


def nutrition_report(entries: list, products: dict):
    """Per-portion estimates, so an implausible amount or value shows up before the upload."""
    open_lines, totals = [], {}
    for entry in entries:
        kcal = protein = Decimal(0)
        complete, counted = True, False
        for item in entry.ingredients:
            product = products.get(alias_key(item.name)) if item.name else None
            eaten = grams(item, weights_of(product) if product else {})
            if eaten is None or (eaten and product is None):
                open_lines.append(f'{entry.title}: {item.line!r}')
                complete = False
                continue
            if eaten:
                counted = True
                kcal += eaten*product.kcal/100
                protein += eaten*product.protein_g/100
        if complete and counted and entry.servings:
            totals[entry.title] = (kcal/entry.servings.amount, protein/entry.servings.amount, entry.dish_types[0])
    for line in open_lines:
        print(f'Notice: no estimate possible for {line}')
    for title, (kcal, protein, kind) in sorted(totals.items()):
        if kcal > 1200 or (kind == 'main' and kcal < 150):
            print(f'Notice: {title!r} has about {kcal:.0f} kcal and {protein:.0f} g protein per portion. Check amounts and servings.')
    print(f'{len(totals)} of {len(entries)} recipes have estimated nutrition.')


def check(folder: Path) -> int:
    """Validate every answer and merge the valid recipes into one uploadable file."""
    known = {}
    for path in sorted((folder/'input').glob('*.json')) if (folder/'input').exists() else ():
        for item in json.loads(path.read_text(encoding='utf-8'))['recipes']:
            known[item['id']] = item
    errors, merged, seen = [], [], {}
    uses = defaultdict(lambda: defaultdict(Counter))
    for path in sorted((folder/'output').glob('*.json')):
        try:
            entries = read_entries(path.read_bytes())
        except FormatError as error:
            errors.append(f'{path.name}: {error}')
            continue
        for index, raw in enumerate(entries, 1):
            place = f'{path.name} #{index} {raw.get("title") if isinstance(raw, dict) else ""}'.strip()
            try:
                entry = RecipeEntry.model_validate(raw)
            except ValidationError as error:
                errors.extend(f'{place}: {problem}' for problem in problems(error))
                continue
            if entry.id in seen:
                errors.append(f'{place}: id already used in {seen[entry.id]}')
                continue
            seen[entry.id] = path.name
            found = []
            if entry.id in known:
                expected, given = Counter(known[entry.id]['ingredient_lines']), Counter(item.line for item in entry.ingredients)
                found += [f'{place}: ingredient line missing: {line!r}' for line in (expected-given)]
                found += [f'{place}: ingredient line does not match the source exactly: {line!r}' for line in (given-expected)]
            elif entry.new is None:
                found.append(f'{place}: unknown id. A recipe that is not in input/ needs "new"')
            if found:
                errors.extend(found)
                continue
            for item in entry.ingredients:
                if misread(item):
                    print(f'Notice: {place}: {item.line!r} was recorded as {item.amount:f} {item.unit}. Keep it only if that is intended.')
                if item.name and not item.to_taste:
                    uses[alias_key(item.name)]['unit'][item.unit] += 1
                    uses[alias_key(item.name)]['section'][item.section] += 1
            merged.append(entry)
    for name, values in sorted(uses.items()):
        for field, counts in values.items():
            if len([value for value in counts if value is not None]) > 1:
                print(f'Notice: {name!r} uses several values for {field}: {dict(counts)}. The shopping list cannot add up different units.')
    products = products_of(folder, errors)
    if products:
        nutrition_report(merged, products)
    for error in errors:
        print(f'Error: {error}')
    missing = [item['title'] for id, item in known.items() if id not in seen]
    if missing:
        print(f'{len(missing)} recipes still open, for example: {", ".join(missing[:5])}')
    if merged:
        target = folder/'kredenz-recipes.json'
        used = {alias_key(item.name) for entry in merged for item in entry.ingredients if item.name}
        document = {'format': FORMAT, 'version': VERSION, 'recipes': [entry.model_dump(mode='python') for entry in merged]}
        if products:
            document['products'] = [product.model_dump(mode='python', exclude_none=True) for key, product in sorted(products.items()) if key in used]
        target.write_text(json.dumps(document,
                                     ensure_ascii=False, indent=1, default=lambda value: float(value)), encoding='utf-8')
        lines = [item for entry in merged for item in entry.ingredients]
        print(f'{len(merged)} valid recipes, {sum(item.certain for item in lines)} of {len(lines)} ingredient lines certain: {target}')
    return 1 if errors or not merged else 0


def main():
    parser = argparse.ArgumentParser(description='Exchange recipes with an agent through local files')
    commands = parser.add_subparsers(dest='command', required=True)
    first = commands.add_parser('prepare', help='Split a Mela export into batches without images')
    first.add_argument('export', type=Path)
    first.add_argument('folder', type=Path)
    first.add_argument('--batch-size', type=int, default=10, choices=range(1, 51), metavar='1-50')
    second = commands.add_parser('check', help='Validate answers and merge them for upload')
    second.add_argument('folder', type=Path)
    arguments = parser.parse_args()
    try:
        sys.exit(prepare(arguments.export, arguments.folder, arguments.batch_size) if arguments.command == 'prepare' else check(arguments.folder))
    except ImportFailure as error:
        sys.exit(f'The export was rejected: {error.code}')


if __name__ == '__main__':
    main()
