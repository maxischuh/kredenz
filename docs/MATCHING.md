# Voting with changing groups

Each round belongs to a household and planning week. Keep the latest valid vote per profile and recipe. Swipe left for no this week, right for yes, up for favorite and down for maybe. Permanent hiding is separate.

## Evaluation order

Intersect active voters with people eating from this production, including packed lunches. Count each profile once. Nonvoting guests increase demand. Safety exclusions apply to everyone eating.

1. No eligible voters → manual selection.
2. Any eligible no → rejected even with missing votes.
3. Any missing vote → pending.
4. Otherwise matched. Average 100 per favorite, 80 per yes and 40 per maybe for ranking independent of group size.

A maybe is a weak yes. The status `review` only remains in snapshots confirmed earlier.

Offer additional cards if matches run out. Never override a veto silently. Joining can reopen draft evaluation. Recompute drafts after departure. Preserve confirmed snapshots until a change is accepted. Keep historical votes in their original round. Before completion show only the user's own choices, shared matches and who is still choosing.

## How many cards

People vote once a week and see no more cards than the week needs. `rounds/dealing.py` holds the arithmetic, without a database.

1. **Needed** comes from the normal week set in administration, by default 7 mains, 2 breakfasts, 1 snack, 1 dessert and no sides.
2. A person's cards of one type end when they like enough: as many as are missing when voting alone, half as many again when others vote too, so that some may be refused. The round holds twice that number to choose from. With the defaults, two people see 18 to 36 cards at the start.
3. Dishes others already liked come first, favourites before the rest. A dish with a no is never shown again. So later voters usually need only as many cards as there are dishes to find.
4. Once a type is covered, its cards disappear for everyone. When every type is covered, voting is over.
5. If the cards run out first, "Show new cards" deals recipes nobody has seen, only for what is still missing.

`rounds/deck.py` chooses the recipes:

- Dishes everyone agreed on earlier but never cooked come first.
- Dishes cooked or jointly rejected in the last four weeks come last. Only complete rounds count, so a deck never hints at an unfinished vote.
- At most two mains are treats. The rest is a stable shuffle per household and week.
- Recipes without a serving count cannot be scaled, so they are counted and left out. Sauces and drinks never appear.

A week with a confirmed plan, or a draft filled from its vote, is set: Discover then says so and shows no cards.

## Wishes

Someone who already knows what they want finds the dish in Discover or opens its recipe, instead of waiting for its card.

- A wish is that person's favourite vote and starts the week's vote if nobody has yet. The usual cards are still dealt around it.
- The others see it before all other cards, even when the week is already covered. A no rejects it like any dish. Taking the vote back also takes back the wish.
- The card does not say that it is a wish or whose, because votes are private.
- Agreed wishes count beyond the normal week, up to seven per type. A wished dessert gets a place even if the week normally has none.
- Sauces, drinks and recipes without a serving count cannot be wished for, nor can anything for a confirmed week.

## Filling the week

`plans/filling.py` turns a complete round into a new draft. Agreed wishes come first, then matches by score, with a stable draw for ties.

- Each main is used once. Seven dinners are split over the winners; with too few winners a dish lasts at most two days and the remaining days are reported as gaps.
- Mains are cooked for dinner. Lunch is the previous evening's dish in the same production, or the one from two evenings before if yesterday's is marked as a poor leftover and the older one keeps. Monday's lunch stays open, because Sunday belongs to another week. Only a household without dinners cooks for lunch. Dishes marked as good leftovers get the longer blocks, treats move towards the weekend.
- Side dishes join dinners, one evening each, with the dinner portions.
- Breakfasts start with Sunday and Saturday. A snack covers up to three days, a dessert Saturday and Sunday, limited by the recipe's own yield.
- Portions are split evenly over active members and can be edited afterwards.
