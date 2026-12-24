# Shopping and offline synchronization

## Demand

1. Start with approved productions including breakfast and snacks. Never produce a lunch already covered by dinner twice.
2. Deduct eligible prepared batches. Expand residual production to ingredients and retain recipe provenance.
3. Group by canonical ingredient, state and compatible unit. Normalize kg to g and litres to ml. Require confirmed conversions between count, volume and mass. Show unresolved quantities separately.
4. Reserve valid stock by earliest usable expiry per consumption day. Remaining need = max(0, demand − assigned stock). Avoid duplicate component deductions.
5. Round up package counts for suitable sizes. Show net need, purchase amount, leftovers and recipes. Buy exact amounts for loose goods. Amounts are calculated and stored exactly; the display shortens fractions with three or more decimals.
6. Keep manual items and track purchased quantities on replanning. Reopen only an unmet increase.

## Route

Default order is produce, bakery, dry goods, canned goods and sauces, refrigerated, meat and fish, miscellaneous, frozen. Customize per store. Product overrides precede category defaults. Sort within sections by selected locale. Unknown products go to miscellaneous before frozen. Shared section IDs are language-independent.

## Synchronization

Send client_operation_id, item_id, expected_revision and desired end state. Send explicit checked booleans. Queue offline in IndexedDB. Replay in order per item, independently across items.

Check operation history before revision. Identical retries return the stored result. Reusing an ID with different content returns 409. On stale revision fetch current state, accept identical outcomes and surface conflicting edits. WebSockets only notify authorized households. Refresh the entire list after reconnect.

Synchronizing never moves the list or takes a tick back. The answer to an own change stays visible until the loaded list has at least its revision. The regular refresh is silent.

What happens in the background never changes the layout. The status line has a fixed height and is the only place for the connection, a new calculation and open questions. Waiting changes are marked only without a connection or after four seconds. A passing server error is not reported while a list is on the screen. The number of packages covers the whole amount, so ticking does not change it.

A tick stores who made it (`purchased_by`) and has that person's color: a check mark for the own ones, the initial or picture of the avatar for others. Unticking clears it.

Each waiting change stores what the person saw: name, unit, amount to buy, need and tick. After a rejection the client compares this with the next loaded list. If the shared tick already is the wanted one, it drops the change. If only the revision moved, for example after a recalculation, it sends the choice again as a new operation. If anything visible changed, the item is gone or the list needs recalculation, it asks and never overwrites silently. The tick turns into a question mark of the same size; the question opens at the item when someone taps it or the status line. The rules are in `frontend/src/offline/settle.ts`.

## Everything else offline

Only an answer from Kredenz counts as a connection: a phone away from home still has internet. Known reads of a household are saved in IndexedDB as they are answered. A few seconds after start, and again after every change, the client also reads the current weeks, their recipes, stock and the two voting weeks one by one, so nothing needs to be opened first. A saved copy is used only when the server does not answer, and the page says from when it is. Photos and the settings of a household are not saved, and at most 300 copies are kept per household.

Without a connection you can vote on the cards already dealt, record cooked and eaten meals, close or reopen a meal and add shopping items. The entries wait on the device and already count there, so food cooked a moment ago can be eaten. They are sent in recorded order, always under the same operation ID.

An entry the server rejects is shown with two choices: save it anyway, based on the current state, or discard it. Entries that build on it wait; all others are sent. Votes have no operation ID. If the shared vote is one this device never knew, the person voted differently on another device and is asked as well.

Plan changes, wishes, starting a choice, recalculation and administration need a connection.

## Tests

Peppers 300 + 200 + 250 g minus 150 g stock leave 600 g. Two 500 g packs leave 400 g. One litre plus 250 ml equals 1,250 ml. Two pieces without a weight stay separate. Replaying an offline operation twice changes revision once.
