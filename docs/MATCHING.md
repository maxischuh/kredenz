# Voting with changing groups

Each round belongs to a household and planning week. Keep the latest valid vote per profile and recipe. Swipe left for no this week, right for yes, up for favorite and down for maybe. Permanent hiding is separate.

## Evaluation order

Intersect active voters with people eating from this production, including packed lunches. Count each profile once. Nonvoting guests increase demand. Safety exclusions apply to everyone eating.

1. No eligible voters → manual selection.
2. Any eligible no → rejected even with missing votes.
3. Any missing vote → pending.
4. Otherwise matched. Average 100 per favorite, 80 per yes and 40 per maybe for ranking independent of group size.

A maybe is a weak yes. The status `review` only remains in snapshots confirmed earlier.

Offer additional cards if matches run out. Never override a veto silently. Joining can reopen draft evaluation. Recompute drafts after departure. Preserve confirmed snapshots until a change is accepted. Keep historical votes in their original round. Before completion show only the user's choices and group progress.

## Suggested deck

`rounds/suggestion.py` proposes two cards per dish the household wants to cook in a normal week: by default 14 mains, 4 breakfasts, 2 snacks and 2 desserts. Sides, sauces and drinks never appear.

- Recipes without a serving count cannot be scaled, so they are counted and left out.
- Dishes cooked or jointly rejected in the last four weeks come last. Only complete rounds count, so a deck never hints at an unfinished vote.
- At most two mains are treats. The rest is a stable shuffle per household, week and seed.

## Filling the week

`plans/filling.py` turns a complete round into a new draft. Matches are ordered by score, with a stable draw for ties.

- Each main is used once. Seven dinners are split over the winners; with too few winners a dish lasts at most two days and the remaining days are reported as gaps.
- Lunch is the previous evening's dish in the same production. Dishes marked as good leftovers get the longer blocks, treats move towards the weekend.
- Breakfasts start with Sunday and Saturday. A snack covers up to three days, a dessert Saturday and Sunday, limited by the recipe's own yield.
- Portions are split evenly over active members and can be edited afterwards.
