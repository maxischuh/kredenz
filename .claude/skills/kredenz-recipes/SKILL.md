---
name: kredenz-recipes
description: Turn recipes into structured data for Kredenz. Use to sort and enrich an existing Mela export (dish type, servings, shopping amounts) and to add new recipes from cookbook photos, scans, PDFs or web pages. Produces one kredenz-recipes JSON file for upload in the Kredenz library.
---

# Recipes for Kredenz

Kredenz plans a household's week. People vote on a small deck of suitable dishes, the winners fill the week, portions are scaled and one shopping list is created. That only works when every recipe says **what kind of dish it is, how many portions it makes and exactly what to buy**. Supply those facts. Never guess silently: an honest `certain: false` or `null` is useful, a confident wrong number ends up in the shopping cart.

## Workflow

Work in a folder below `data/`, which Git ignores. Recipes, photos and results are private and never belong in a commit. Run the commands from `backend/`.

**A. Existing Mela recipes**

1. `.venv/bin/python -m app.modules.imports.recipe_tool prepare <export.melarecipes> ../data/recipes/<job>`
2. For each `input/batch-NNN.json`, read the recipes yourself and write `output/batch-NNN.json`. Do one batch at a time and judge each recipe from its full text. Do not classify with a keyword script.
3. After every few batches run `.venv/bin/python -m app.modules.imports.recipe_tool check ../data/recipes/<job>`. Fix every error. Look at every notice: an amount that differs from the printed weight is often a misreading, and an ingredient with several units or sections must settle on one.
4. To resume, continue with the input batches that have no output file.

**B. Cookbooks and other new recipes**

1. Create `../data/recipes/<book>/output/` and write `output/pages-NNN.json`, about ten recipes per file.
2. Read each page image or PDF page. Check amounts twice, especially fractions (½, ¼), and `EL` against `TL`. If a number is unreadable, set `certain: false` and add a question.
3. Fill `new` for every recipe. Skip pages without a recipe. If a recipe refers to another page (a basic dough or sauce), include those ingredients in the recipe when you have that page; otherwise add a question.
4. Run `check` as above.

**Nutrition estimates.** Give every named product one estimate per 100 g in `<job>/products.json` (`{"products": [...]}`), reusing earlier values for known products. `check` merges them into the upload file, lists lines it cannot calculate and portions that look implausible. Kredenz computes calories and protein per portion from them and shows them as estimates.

When `check` reports no errors, upload `data/recipes/<job>/kredenz-recipes.json` in the Kredenz library under import. Uploading again is safe: unchanged recipes stay unchanged and corrections people made in the app are kept.

At the end, report the number of recipes per dish type, how many servings were estimated, how many ingredient lines are uncertain, and every question for the user.

## File format

```json
{"format": "kredenz-recipes", "version": 1, "recipes": [{
  "id": "book:gruene-kueche:042:linsencurry",
  "title": "Linsencurry mit Spinat",
  "dish_types": ["main"],
  "treat": false,
  "good_leftover": true,
  "cuisine": "Indisch",
  "servings": {"amount": 4, "basis": "stated"},
  "active_min": 20,
  "ingredients": [
    {"line": "250 g rote Linsen", "name": "Rote Linsen", "amount": 250, "unit": "g", "section": "dry_goods", "certain": true},
    {"line": "2 Zwiebeln", "name": "Zwiebel", "amount": 160, "unit": "g", "section": "produce", "certain": true},
    {"line": "Salz", "name": "Salz", "to_taste": true, "section": "dry_goods", "certain": true},
    {"line": "etwas Joghurt zum Servieren", "name": "Joghurt", "amount": 100, "unit": "g", "section": "refrigerated", "certain": false}
  ],
  "parts": ["zwiebeln würfeln", "reis kochen"],
  "questions": ["Joghurtmenge ist geschätzt."],
  "new": {
    "source": "Grüne Küche, S. 42",
    "instructions": ["Zwiebeln würfeln und 5 Minuten in Öl anschwitzen.", "Linsen und 600 ml Wasser zugeben, 15 Minuten köcheln."],
    "total_min": 35
  }
}]}
```

Use exactly these fields; unknown ones are rejected. Always write every field except `new`, `group`, `to_taste` and `eaten_g`, using `null` or `[]` when there is nothing to say.

| Field | Rule |
| --- | --- |
| `id` | Existing recipe: copy it unchanged. New recipe: `book:<book>:<page>:<title>` in lowercase ASCII with hyphens. It must stay the same if the job is repeated |
| `title` | The dish name people will vote on, ideally under 50 characters. Keep a good title unchanged. Remove site names, `Rezept`, authors, marketing and capitals (`Linsentopf \| Rezept \| Beispielseite` → `Linsentopf`). If the title says nothing about the dish, name it from its ingredients and steps. The original stays visible in the app |
| `dish_types` | One to three, best fit first (see below) |
| `treat` | `true` for indulgent food you would not eat often: deep-fried, very rich, mostly sugar. Judge the dish, not a single ingredient |
| `good_leftover` | `true` if it reheats or travels well as next-day lunch (stews, curries, bakes, grain salads). `false` if it suffers (crisp, fried, dressed leaves). `null` if unclear. This is about quality, not food safety: never state how long food keeps |
| `cuisine` | Where the dish comes from, as a German adjective such as `Thailändisch`, `Italienisch` or `Schwäbisch`; the library filters by the groups Asiatisch, Indisch, Orientalisch, Mediterran, Italienisch, Europäisch, Mexikanisch and Amerikanisch. `null` if it belongs to none |
| `servings` | `stated` if the source names portions or people. Otherwise `estimated` from the total amount: a main portion is roughly 400–600 g of food, or 80–100 g dry pasta, rice or pulses. For pieces (12 muffins, 1 cake) count sensible portions. `null` only when even an estimate is impossible |
| `active_min` | Hands-on minutes if the steps make this clear, otherwise `null`. Baking, simmering and resting are not active |
| `parts` | Preparation that other recipes could share, in German lowercase, `ingredient + verb` or the name of a base: `zwiebeln würfeln`, `reis kochen`, `tomatensauce`, `hähnchen anbraten`. At most five. Use identical wording for identical work across all files |
| `questions` | Short German notes for the user about anything you could not settle |
| `new` | Only for recipes that are not in `input/`: `source` (book and page, or site), `instructions`, and if known `url`, `description`, `notes`, `prep_min`, `cook_min`, `total_min`, `nutrition` (only values printed in the source, for example `pro Portion: 520 kcal, 31 g Eiweiß`) |

### Dish types

| Type | Meaning |
| --- | --- |
| `main` | Filling lunch or dinner. Soups, substantial salads and savoury bakes count |
| `breakfast` | Muesli, porridge, egg dishes, pancakes meant for the morning |
| `snack` | Small and storable: bars, energy balls, crackers, savoury bites |
| `dessert` | Sweets, cakes, cookies, ice cream |
| `side` | Accompanies a main, including bread |
| `sauce` | Sauces, dips, dressings, spreads, spice mixes |
| `drink` | Any beverage |

Add a second type only if people would really choose it for both, such as `["breakfast", "dessert"]` for waffles. A dish listed as `main` can become dinner for the whole household, so never use it for cake, dips or drinks.

### Ingredients

- Return **every** source line once. For existing recipes `line` is copied character for character from `ingredient_lines`. For new recipes write the line as printed. Headings such as "Für die Sauce" go into `group`, not into `line`.
- Exports sometimes turn an ingredient into a heading (`# 1½ Zehen Knoblauch`). You cannot return a heading as a line, so ask about it in `questions`.
- Amounts are for the whole recipe as written, not per portion. Add what is on the line, including "plus 1 EL zum Braten".
- `name` is the product to buy: German, singular, without preparation or brand: "2 rote Zwiebeln, fein gehackt" → `Rote Zwiebel`. Always use the same name for the same product, and keep really different products apart (`Kokosmilch` and `Kokosraspel`).
- **One unit per product everywhere.** Different units for one product cannot be added up. Liquids use `ml`. Solids use `g`. Use `count` only for eggs, lemons, limes, avocados, bread rolls, wraps, and bunches of herbs.
- `section` is the aisle: `produce`, `bakery`, `dry_goods` (pasta, flour, spices, oil), `canned_goods`, `refrigerated`, `meat_fish`, `frozen`, `miscellaneous`.
- `to_taste: true` for water, salt, pepper and pinches without an amount. These never appear on the shopping list.
- `certain: true` needs a name plus amount and unit, or `to_taste`. Converting with the table below counts as certain. Ranges use the higher number. Anything you had to imagine is `certain: false`, with your best guess or `null`.
- Choices ("Butter oder Öl") use the first option. Optional ingredients stay, with `certain: false`.
- If one line holds several products ("Salz, Pfeffer, 1 TL Kümmel"), record the one that must be bought.

| Source | Use |
| --- | --- |
| 1 EL / 1 TL liquid | 15 ml / 5 ml |
| 1 EL / 1 TL spice or dried herb | 8 g / 3 g |
| 1 EL flour, sugar, butter, honey, tomato paste | 10 g, 12 g, 15 g, 20 g, 15 g |
| 1 onion, shallot, garlic clove | 80 g, 25 g, 4 g |
| 1 carrot, potato, tomato, pepper, courgette | 80 g, 120 g, 100 g, 160 g, 200 g |
| 1 cucumber, leek, spring onion, 1 cm ginger | 400 g, 200 g, 20 g, 8 g |
| 1 can or pack | printed net weight; tomatoes and pulses 400 g, coconut milk 400 ml |
| 1 cup (US) | 240 ml; flour 125 g, sugar 200 g, rice 190 g, oats 90 g |

### Product estimates

```json
{"name": "Kichererbsen (Dose)", "kcal": 130, "protein_g": 7, "fibre_g": 6, "carbs_g": 17, "fat_g": 2.5, "edible": 0.6}
```

| Field | Rule |
| --- | --- |
| `name` | Exactly the `name` used in the ingredient lines |
| `kcal` … `fat_g` | Typical values per 100 g of the eaten product, in the form the amounts are given (dry pasta, raw meat) |
| `piece_g` | Grams for one `count`. Required for products counted in pieces or bunches |
| `ml_g` | Grams per millilitre when it is not about 1 (oil 0.92, syrup 1.3) |
| `edible` | Eaten share of the bought amount when below 1: bones, peel, liquid in a can |

Set `eaten_g` on a single ingredient line when what is eaten differs from that rule: absorbed frying oil, a can given by drained weight, discarded marinade, `0` for something not eaten. Use `eaten_g` as well for a line without an amount that still matters.

## Writing new recipes well

- Keep the source language. Never translate the ingredient lines or steps.
- Write the steps in your own short words. Do not copy a book's prose, introductions or anecdotes; note the page instead.
- One action per step, in cooking order, starting with the verb or ingredient. Six to ten steps are usually enough.
- Name heat, time and how to tell it is done: "Bei 200 °C Ober-/Unterhitze 25 Minuten backen, bis die Kruste goldbraun ist."
- Every ingredient is used in a step, and every step only uses listed ingredients.
- Keep the author's quantities, temperatures and safety advice. Do not make a dish "healthier" or invent tips.
