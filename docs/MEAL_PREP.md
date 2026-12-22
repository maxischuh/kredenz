# Preparation, equipment and shelf life

## Kitchen resources

Each household describes its own equipment (burners, ovens, appliances, storage) with a capacity and whether a step occupies it exclusively. Nothing is assumed. Configure cooks by availability window. A second available cook permits parallel manual work. Diners do not automatically count as cooks.

## Reuse

Separate common purchases, prepared ingredients and finished components. Onion rings and diced onions share purchasing but require separate preparation. Combine only confirmed component versions with identical cut, state, seasoning and allergens plus compatible storage and capacity. Require review of free-text suggestions.

Monday needs 600 g sauce and Tuesday 400 g. One 1,000 g batch uses 1,200 g tomatoes. Purchase 1,200 g once. The remaining 400 g retain the original preparation time. With 200 g eligible sauce already reserved for Tuesday produce 800 g using 960 g tomatoes under linear scaling. Verify time and capacity separately.

## Scheduling

Each step has id, production_id, duration in minutes, predecessor IDs, equipment quantities, active cooks, earliest start, latest end and output. Split preheating, loading, passive cooking and removal. Passive cooking holds equipment and only explicitly required labor. Reject cycles. Use half-open intervals [start,end).

Sort topologically. Prioritize ready steps with longest remaining path. Find the first window satisfying all resources. Try another order on conflict. Elapsed time spans earliest start to latest end. Person-minutes sum duration times active cooks.

One-cook test in minutes. Chop 0–10, passive oven 10–35, active dressing 10–15, active snack 15–25, plate 35–40. Expect 40 elapsed and 30 person-minutes. A second oven step requested during baking must wait until minute 35. A step needing more burners than available is rescheduled.

## Shelf life

Use [BfR guidance](https://www.bfr.bund.de/assets/01_Ver%C3%B6ffentlichungen/FAQ_deutsch/faq-vorkochen-fuer-mehrere-tage.pdf) for domain review. The general two-to-three-day guidance for properly chilled cooked dishes is no guarantee for individual foods. Apply product-specific restrictions and shorter limits.

- Track state, location, provenance, preparation, opening, cooling, freezing, thawing and rule source. Separate use-by from best-before.
- Check through actual consumption including packed lunches. Flag uncertain deadlines or cooling conditions. Reject consumption at or beyond an exclusive deadline.
- Schedule prompt portioning and cooling. Plan freezing and thawing only with confirmed suitability, timing and space. Never invent extensions. Freezing a finished dish pauses its own recorded deadline and thawing resumes only the time that was left.
- Preserve input history when combining ingredients. Processing does not automatically reset expiry. Revalidate dependent reservations after meal changes.

## Tracked physical storage

Review a usable capacity budget after untracked household occupancy. That budget includes both tracked actual food and proposed output. Tracked placement states/units and actual transitions are explicit; do not infer a fridge/freezer from ingredient names. New or increased untracked stock and location/thermal moves require budget review, preserving the old numeric value until confirmed again. A decrease conservatively preserves that value.

A fixed container keeps its full occupied space until the final portion is used. Only explicit linear_remaining review allows proportional release against the reviewed quantity. Exact ratios remain authoritative; displayed recurring decimals are flagged/upward rounded. Quarantined food still occupies space. Actual disposal/consumption changes physical quantity; future projected use only changes planning holds. Calendar passage never substitutes for those actual records.

Use approved explicit times for recipe consumption and conservatively retain input-component space until the output-ready boundary. Missing component preparation workflows and unreviewed frozen inputs remain actionable conflicts, not invented operations. Reviewed component workflows now schedule residual preparation (see API.md Component workflows); frozen-stock thaw jobs and component output capacity are not modeled.
