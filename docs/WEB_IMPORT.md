# Import from a web address

In the library choose **Import recipes**, paste the address of a recipe page and choose **Add recipe**. The server opens the page once and stores the recipe and its photo. It never visits the page again by itself.

## What is read

Only the [schema.org Recipe](https://schema.org/Recipe) data that recipe sites publish for search engines, as JSON-LD or microdata. The visible text is not interpreted and no AI is involved. A page without this data gives RECIPE_NOT_FOUND.

The data becomes the same source fields as a [Mela recipe](MELA_IMPORT.md), so parsing, versions, corrections and warnings are shared.

| Page | Stored as |
| --- | --- |
| name, description, recipeCategory, recipeCuisine | Title, description, categories |
| recipeYield | Servings only when stated as such. “30 cookies” is flagged |
| prepTime, cookTime, totalTime | Minutes. Never added up or guessed |
| recipeIngredient | One line each, original wording |
| recipeInstructions | One line per step; sections become group headings |
| nutrition | Per serving, as the format defines it, or per 100 g/ml when the page says so. Ambiguous numbers are dropped |
| image | The first of up to three photos that loads |

## Repeating an import

A page is recognized by its address without scheme, `www.`, tracking parameters and fragment. Importing it again updates the recipe and keeps corrections. If the photo is missing the second time, the earlier one stays. A page that is already the source of a recipe from another import is reported as unchanged, not duplicated.

## Network rules

Kredenz has no passwords, so a pasted address must not open a way into the home network.

- Only http and https on their standard ports, without credentials in the address.
- Every address a name resolves to must be public. The connection goes to exactly the checked address, and each of at most five redirects is checked again.
- Limits: 5 MiB per page, 10 MiB per photo, 10 seconds per network step and about 30 seconds per download. Compressed answers count unpacked.
- No cookies, referrer or household data are sent. The website sees the server's public address and a request that names Kredenz.

Sites that refuse automated reading give PAGE_REFUSED. Kredenz does not work around that.
