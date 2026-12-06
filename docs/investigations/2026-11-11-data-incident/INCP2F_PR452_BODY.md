## What

A follow-up to INC-P2, under its existing switch `ENABLE_PRICE_NOT_LOST` (default off, unset on web). No new switch. With the switch off, nothing changes.

In a price search, the Shopify step takes the cheapest row of all Shopify stores. With the switch on, that row is kept on the request (parked), so a search that runs out of time still returns a genuine price. When the cheapest row was converted (a store that prices in dollars), nothing was parked, and a genuine local row from the same step was lost.

Now, when the cheapest row is converted or an auction marketplace seller, the cheapest genuine row of that step is parked. In that case no rows are added as candidates, as before. When the cheapest row is genuine, everything is as before.

The change is one method, `_p2_park_reseller`, in `app/services/structured_comparison_service.py`.

## Tests

- `tests/test_inc_p2f_cheapest_genuine_park.py`: 28 pass. Four rows fail on main's code and pass now. The others hold main's behaviour, including the normal path of a pair.
- The P2, PC1, Shopify wiring and in-stock files and the other related test files pass.
- Changed versions of the new lines each fail at least one test.

## How a search ends, with the switch on (the case above)

| Ending | Before | After |
|---|---|---|
| The search runs out of time | no price | the genuine row |
| A later step finds a price | that price | the same |
| A later step finds nothing | the step's cheapest row | the same |

## Limits

- When a later step finds nothing, the step's fallback is still its cheapest row, converted or not, as before.
- The park trusts the matcher's verdict on each row, as before.
- An out-of-stock genuine row can be parked over a dearer in-stock one.

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns.
- The switch stays off. It is tested in the window of `ENABLE_PRICE_NOT_LOST`, on the owner's typed sentence.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

