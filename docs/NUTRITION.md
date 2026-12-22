# Nutrition and presentation

## Sources

Import generic foods locally from [BLS](https://blsdb.de/download). Attribute Max Rubner-Institut (2025), Bundeslebensmittelschlüssel (BLS), Version 4.0, Deutsche Nährstoffdatenbank, CC BY 4.0. Identify modifications. Product labels and confirmed custom entries can supersede generic profiles. Review data and licensing before adding Open Food Facts later.

Show unambiguous per-serving Mela data immediately. Store complete calculations separately. Use one source per metric and show basis, version, review state and conflicts for resolution. Unconfirmed AI mappings remain unverified.

## Calculation

1. Distinguish raw, cooked, dry and drained. A 400 g can with confirmed 240 g drained weight costs one can and contributes 240 g.
2. For each nutrient sum edible grams multiplied by value per 100 g divided by 100. Count components once, divide by actual yield and apply personal portion factors to absolute amounts.
3. Track coverage separately. Missing protein from a relevant input makes protein incomplete. Missing fibre alone leaves protein density available.
4. Compute with decimals. Protein score = 10 × protein grams / kcal. Fibre score = 100 × fibre grams / kcal. Return null for missing required inputs or kcal ≤ 0. Reject negative nutrient values.
5. Compare unrounded scores. Display two decimals using half-up rounding and the selected locale. Show extra precision in details if rounding crosses a threshold.

| Protein minimum | Label and color |
| --- | --- |
| 1.00 | Very high, dark green |
| 0.80 | High, light green |
| 0.65 | Good, yellow |
| 0.50 | Moderate, orange |
| 0.00 | Low, red |

Allow continuous color interpolation. Low density never excludes a dish. The fibre thresholds are 1.0, 1.5 and 2.0 g/100 kcal. Make protein and fibre tags configurable. Keep high-carbohydrate and guilty pleasure tags manual initially.

## Tests

- 580 kcal, 42 g protein, 14 g fibre give 0.72 and 2.41. Doubling a portion preserves both.
- At 500 kcal, 25, 32.5, 40 and 50 g protein hit the four upper thresholds exactly.
- 200 g at 150 kcal and 10 g protein per 100 g plus 100 g at 200 kcal and 30 g protein per 100 g gives two servings of 250 kcal and 25 g protein each.
- Sum actual planned intake per person over the week. Recompute daily density from totals. Flag missing meals and incomplete days. Personal targets are optional.

## BLS 4.0 input contract

The official [download](https://blsdb.de/download) package is BLS_4_0_2025_DE.zip. Its primary workbook is BLS_4_0_Daten_2025_DE.xlsx, with a matching BLS_4_0_Components_DE_EN.xlsx reference workbook. The primary sheet name identifies the 4.0/2025 German release; both German and English food names are retained as source data. The reader validates exact target header names, unique code/name columns, source origin/reference columns and component units before accepting any food rows.

| Application metric | Verified component | Unit per 100 g edible portion |
| --- | --- | --- |
| kcal | ENERCC | kcal |
| protein_g | PROT625 | g |
| fibre_g | FIBT | g |
| carbs_g | CHO | g |
| fat_g | FAT | g |

Do not infer mappings from similar component names or use ENERCJ as kcal. The 4.0 release contains 7,140 foods, up to six fractional digits in the selected concentration values and 104 nonnumeric target cells. Preserve source qualifiers <LOD, <LOQ, <LOD or <LOQ, TR and '-' with null numeric values. Do not convert them to zero. Nutrient concentration storage must retain this precision; consumption/purchase quantities remain NUMERIC(14,4). Imported values and their origins/references remain attributable to their dataset/file version. New datasets must not silently overwrite profiles already used by confirmed mappings.

The local reader uses openpyxl in read-only/data-only mode with external links disabled and defusedxml enabled, bounded ZIP metadata/row counts and no network access. The public source files remain outside Git and production build contexts. Synthetic workbooks cover automated tests.

## Components and batches

Component inputs pin an explicit nutrient profile and edible mass; the ingredient's current default profile is never substituted and purchase quantity is never used as edible mass. Batch totals are absolute sums for the nominal output, multiplied per metric by an explicitly reviewed retention factor (0 to 10, so absorbed fat can exceed 1). A metric without a reviewed factor, pinned profile, confirmed input or edible mass is unknown rather than assumed retained. A recipe uses a component through its explicit use only, scaled linearly and counted once in place of the replaced source line. Actual cooking batches compute from recorded input lots over the recorded output (see API.md, Actual batch nutrition); see the API contract for what is covered per meal.
