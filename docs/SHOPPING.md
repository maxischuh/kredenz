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

## Tests

Peppers 300 + 200 + 250 g minus 150 g stock leave 600 g. Two 500 g packs leave 400 g. One litre plus 250 ml equals 1,250 ml. Two pieces without a weight stay separate. Replaying an offline operation twice changes revision once.
