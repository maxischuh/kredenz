# Features

## Recipes

- Add a recipe by pasting the address of its web page, with photo, times, servings and nutrition where the page states them ([details](WEB_IMPORT.md)).
- Import a `.melarecipe` or `.melarecipes` export. Repeating an import updates changed recipes and keeps your corrections ([details](MELA_IMPORT.md)).
- Library with photos, ingredients, steps, a portion stepper and highlighted quantities and times.
- Dish types (main, breakfast, snack, dessert, side, sauce, drink) and a sorting screen for unreviewed recipes.
- Optionally let a coding agent sort, enrich or transcribe recipes outside Kredenz with the [`kredenz-recipes` skill](../.claude/skills/kredenz-recipes/SKILL.md), then upload the result as one JSON file.

## Deciding together

- Weekly voting rounds with yes, favorite, maybe and no, by swipe or button, with undo.
- A suggested deck that skips recently cooked or rejected dishes and limits indulgent ones.
- Private votes: only your own choices and the group's progress are visible until everyone has voted ([rules](MATCHING.md)).

## Planning

- **Fill the week** turns matches into a draft, with lunch from the previous evening.
- Seven-day view with diners, fractional portions, accountless guests and batches shared between meals and weeks.
- Confirmed weeks are kept as history. Editing one creates a new draft.
- Alternative weeks by preference, time, reuse or variety, with their effect on shopping ([planning](OPTIMIZATION.md)).
- Records for cooking, eating, skipping and leftovers, including freezing and thawing.

## Shopping and stock

- One consolidated list with package rounding, manual items and store-specific aisle order.
- Stock and prepared components are deducted before anything is bought.
- Ticks sync between devices and queue while offline. Conflicting edits are shown, not overwritten ([details](SHOPPING.md)).

## Nutrition

- Values printed in a recipe, calculated values from local food data (German BLS) or labeled estimates.
- Coverage is tracked per nutrient. A missing value is shown as missing, never as zero.
- Protein and fibre density, plus optional personal daily targets ([details](NUTRITION.md)).

## Household and interface

- English and German. Administration sets the default, and everyone can choose their own language.
- No passwords: each person has a personal link ([what that means](CONCEPTS.md#access)).
- Phone-first web app that can be added to the home screen, with a desktop layout and a dark mode.

## Available through the API only

Kitchen equipment, cook availability, recipe workflows, scheduling, food-safety review and cooking release exist in the [API](API.md) but have no screen yet.
