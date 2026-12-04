`ENABLE_PRICE_QUOTE_LOG` stays unset on web, so merging changes nothing for users. The owner's yes sets it later, at a quiet hour; that starts the log-only week the plan wants before UL-b (in Bahrain, a price not quoted in BHD is never selected or shown).

## What
With the switch on, each time `extract_price_from_shopping` picks a Google Shopping row, it prints one INFO line right after the existing `[PRICE] Selected` line:

`PRICE_QUOTE product=Acme_Widget shop=noon.com amount=59.410 raw=$158.00 detected=USD region=us_fallback method=converted_usd`

- **Why at the pick:** shopping rows usually link to a search page, and the display gate hides those prices. A line for shown prices would miss the 59.41 BHD case this is for (was it USD 158 or EUR 144.90, and at which shop?).
- **Log only.** The returned price, the response bodies, the caches, the prompts and the request trace are the same. The text is kept in a local dictionary and the line is built in its own guard, so a fault never changes the price.
- **Log-safe fields:** no space, no `=`, no line break, unprintable characters dropped, capped length. Names and numbers only.
- Files: `app/services/price_service.py` (+33 lines), one CLAUDE.md block, and the new `tests/test_ula_price_quote_log.py`.

## Tests and measures
- **RED at the base** (main f9554c5a): exactly the 5 new rows failed, on assertions only; 15 pin nodes passed. The PC2 file's 108 older rows passed.
- **At the head:** 31 nodes in the unit file.
  - Off in seven spellings gives the same returned price and log records.
  - On gives the same returned price.
  - It also covers the picked row's text, the log-safe fields, a faulty formatter and logger, and the silent listing-count replay.
- **Mutants:** 10 of the lane's own, all killed. The adversary's 15 surviving mutants are killed by its lifted pins.
- **Neighbours:** 106 test files that touch the shopping extractor or read these source files gave 7,487 passed in one process; one failure also fails on main (Windows line endings). At the final head, the unit file gives 31 passed and the 69 files that read these sources give 5,177 passed with the same one failure.

## Review
One adversary: SOUND_WITH_LIMITS, 0 blocking, 0 major, 6 minor.
- Off equals main in 9,344 results (146 inputs, 64 switch mixes).
- On is log only on the normal pick, the Bahrain leg and the broader search.
- 1,486 random picks showed no mismatch, and 92 odd texts and 28 faulty loggers or formatters did no harm.
- Its minors are closed with tests and text only: 11 test nodes lifted, the CLAUDE.md wording fixed, the rest stated below.

## Stated limits
- **Counting:** count shown prices from the `PRICE_OUTCOME` lines with `shown=yes`, and use `PRICE_QUOTE` only to see how a picked row was quoted. One row can print twice in a request, a cached row prints none, and a picked row can be hidden later.
- `detected` is the currency the extractor read: "22.500 BD" reads none unless `ENABLE_SHOPPING_CURRENCY_TRUTH` is on, and "HK$ 990" reads USD.
- Only shopping rows have a price text. A price dict carries the store's own currency (`original_currency`) only for converted adapter prices; UL-b's spec opens with it.
- The line has no ask currency (the app asks for Bahrain only), and `raw` is the shop's own text, which can hold part of a URL or an e-mail.
- A hermetic count is not the production proof.

## Deploy
A merge deploys `web` only. No job's watch patterns name `price_service.py`, `CLAUDE.md` or the new test file. No migration.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
