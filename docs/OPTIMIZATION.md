# Weekly planning

## Inputs and outputs

Each run takes household, local week start, input revision, meals and diners, votes, locked dates, cook availability, equipment, inventory, recipes and settings. Record seeds for random decisions. Return meals, production, allocations, steps, active minutes, elapsed time, nutrition coverage and reasons for each alternative. Drafts never mutate actual inventory.

## Reference algorithm

1. Group meals by production. Allow regrouping. Include carry-in lunches from the prior week and next Monday when planning Sunday.
2. Sum diner portion factors per meal. Deduct only assigned eligible finished servings. Skip zero demand. Scale by required servings divided by confirmed yield. Flag unknown yield.
3. Filter each slot using [votes](MATCHING.md), allergies, resources, expiry and availability. Unresolved safety constraints require review. Validate locks too.
4. Sort slots by increasing candidate count, candidates by preference then recipe ID. Try complete combinations with bounded backtracking. Validate schedule before selection. Report an incomplete search on limit.
5. Share compatible components across slots, recompute demand and time, then compare feasible plans. Break ties by lower person-minutes then stable date and recipe ID.
6. Show up to three distinct plans. Preserve locked slots on swaps and show purchase deltas.

Candidates must fit the meal slot: breakfast takes breakfasts, lunch and dinner take mains, snack takes snacks and desserts, custom slots take everything. A production's current recipe always stays possible because a person chose it. When more suitable matches exist than productions, no dish is used twice in one week (planner version reference-5).

## Scoring

Each metric ranges from 0 to 100. Divide weighted sum by included weight. Omit zero-denominator metrics. When coverage prevents a fair comparison, omit that metric for all alternatives and disclose coverage.

| Metric | Weight | Measure |
| --- | ---: | --- |
| Preference | 25 | Mean match score across productions |
| Nutrition | 20 | Mean of min(1,actual/target) × 100 across configured protein and fibre targets for complete person-days |
| Time | 20 | Clamp 100 × (1 − active person-minutes / available person-minutes) to 0–100 |
| Reuse | 15 | 100 × saved prep operations / baseline operations |
| Variety | 10 | 100 × distinct cuisines / dinners |
| Waste prevention | 10 | 100 × fraction of perishable purchased grams used in time |

Set variety to 35 for diverse mode, reuse to 40 for efficient mode or time to 45 for quick mode. Renormalize. Defer cost optimization until price data exists. Never infer targets from examples.

## Solver extension

Validate the baseline before CP-SAT. Use binary variables per slot and recipe with exactly one selection per required slot. Remove infeasible combinations and pin locks. Scale quantities to integers. Optional intervals model dependencies. Use NoOverlap for exclusive equipment and Cumulative for burners and cooks. Reject infeasible assignments and search again. Log time limits and status. Compare small cases against enumeration.

## Conflicts

Return NO_MATCH, NEEDS_REVIEW, TIME_WINDOW, EQUIPMENT, EXPIRY, LOCK_CONFLICT or SEARCH_LIMIT with affected slot and localized remedy. Never bypass vetoes, allergies or locks. Confirmation checks the input revision and reserves stock atomically to prevent concurrent double allocation.
