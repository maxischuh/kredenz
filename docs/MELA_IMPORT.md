# Mela import contract

Follow the [Mela file format](https://mela.recipes/fileformat/). A .melarecipe is one JSON object. A .melarecipes collection is a ZIP of individual files. Do not rely on direct iCloud synchronization.

## Processing order

1. Verify signed-in membership and file type. Configurable starting limits are 500 MiB uploaded, 500 MiB expanded, 2,000 entries, 20 MiB per entry and 20 megapixels per image. Identify the exceeded limit.
2. Stream ZIP content. Never create paths from archive names. Reject absolute paths, traversal, symlinks, encryption and nested archives. Limit actual bytes read. Validate global limits before database changes.
3. Validate UTF-8 and JSON per entry. Require nonempty string id and title. Preserve unknown fields in the protected original. Report item errors separately. An invalid archive leaves no recipes.
4. Use the exact Mela ID within each household. Digest canonical JSON with sorted object keys and preserved array order. Same current digest means unchanged. Changed content creates a version or reactivates an existing version. Flag conflicting entries sharing an ID within one upload.
5. Write each valid recipe atomically. Preserve overrides and mark needs_review if their source fields changed. Never remove recipes omitted by a later upload.
6. Decode Base64 images individually. Verify image type and dimensions with an image library. Strip metadata from display copies and generate thumbnails. Retain the recipe with a warning for damaged images. Avoid automatic external fetches.
7. Report created, updated, unchanged, failed and separate warnings by entry number and short code. Exclude raw content from logs.

| Source | Mapping |
| --- | --- |
| id, title, text, categories | Identity, original title, description and categories |
| yield | Parse explicit servings only. Flag “1 Blech” and “2–4” |
| prepTime, cookTime, totalTime | Parse hours and minutes, preserve originals. Never infer active work from total |
| ingredients, instructions | Preserve lines and group headings for separate parsing |
| nutrition | Retain text and basis. Require clear basis for per-serving numbers |
| notes, link | Render safe text. Only HTTP(S) sources are clickable |
| favorite, wantToCook, date | Preserve as metadata independently of votes |

## Synthetic reference

[Example](../tests/fixtures/example.melarecipe) imports as four servings and 30 minutes in both locales. Repeat yields unchanged=1. Editing only title yields updated=1 with stable recipe ID. A different household sees created=1.

## Implemented pipeline details

The parser is independent of UI language, database and network. ZIP preflight streams entries without extraction, bounds declared and actual sizes, checks ZIP64 counts before loading metadata, rejects duplicate archive paths, and verifies all global limits before persistence. Raw entry JSON retains unknown fields. Servings accept only explicit positive yields representable as NUMERIC(14,4); unresolved values remain null with warnings. Time parsing never supplies active time.

Display decoding is restricted to JPEG, PNG, WebP and GIF, avoiding formats that invoke external interpreters. Unsupported or damaged images preserve the recipe and protected original with INVALID_IMAGE. Pixel-limit violations reject the upload globally. Sanitized display copies contain no source metadata; thumbnails fit within 480 × 480. Private files use generated keys and restrictive permissions outside the web root. A file import never fetches an image or source URL; only the separate [web import](WEB_IMPORT.md) contacts a website.

Imports also preserve private ingredient corrections across source versions. Unchanged lines retain their profile, quantities and confirmation; changed lines retain local values unconfirmed for review. Unique exact matches are reserved before positional fallback so inserted/reordered source lines cannot consume an unchanged mapping. Reactivating a known version reuses its own line history. Source-choice baselines require explicit review when relevant nutrition, ingredient or yield fields change; title-only imports do not invalidate unchanged corrections.

## Prepared recipe files

An agent can sort and enrich a collection or add cookbook recipes. Its complete instructions are the [`kredenz-recipes` skill](../.claude/skills/kredenz-recipes/SKILL.md); `imports/recipe_format.py` is the authoritative format.

1. `python -m app.modules.imports.recipe_tool prepare <export> <folder>` writes batches of ten recipes without images. It reads and writes local files only.
2. The agent writes one answer file per batch.
3. `python -m app.modules.imports.recipe_tool check <folder>` validates every answer, requires each source ingredient line exactly once, points out amounts that differ from the printed weight and products with several units, and merges the valid recipes into `kredenz-recipes.json`.
4. Upload that file in the library. Each entry is one savepoint, and repeating the upload changes nothing.

Existing recipes are matched by Mela ID and keep their stored source. The file may correct the displayed title; a later rename in Mela wins again. Recipes with a `new` section are stored with source `agent`. Keep exports, scans and answers below the ignored `data/` folder.

The file may also carry `products`: estimated values per 100 g by ingredient name. They fill the eaten mass and nutrient profile of every line the agent mapped, so recipes get calories and protein per portion without manual work. A person's mapping or their own product values always win, and later uploads without `products` keep earlier estimates. Lines whose mass cannot be told stay open, so the recipe shows no value instead of a partial one.
