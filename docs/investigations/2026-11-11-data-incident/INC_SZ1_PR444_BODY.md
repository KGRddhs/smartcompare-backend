`ENABLE_PRICED_SIZE_TRUTH` stays unset on web, so merging changes nothing for users.

**HARD FLIP RULE (ruling ORCH-SZ1-B):** the switch is opened with or after `ENABLE_RESULT_TEXT_TRUTH`, and after `ENABLE_SPEC_SIZE_NO_WINNER`. On its own, it puts a model sentence that names the extracted size ("Priced at 25 BHD for 50ml") beside the priced size, and the VOLUME row can paint a winner.

## What
The owner's phone tests of 22 Nov showed a 100 ml price beside a VOLUME row of "50 ml" (Creed Aventus 166.730 BHD; Versace Eros 25.000 BHD). The VOLUME value is the model's extraction (`specs.volume`), which never looked at the price.

With the new switch on, for fragrances only:
- **The shown price carries its size.** Each SHOWN price whose priced size is known gets `size_ml` on the overview price and the legacy `products` alias price, where no valid `size_ml` (an int of 1..9999) is carried.
  - The size comes from INC-RT1's own reader (`_rt_priced_size_ml`): the price's own size_ml, else the wire view's, else `listing_size_ml` (one strict ml token in the title, else in the size label).
  - This is the field INC-RT1's spec reserved for this unit. per_ml is not added.
- **The VOLUME value agrees.**
  - When the extracted value names another size or several sizes, every wire copy of the side's VOLUME value reads "P ml": `specs.products[i].specs`, `specs_comparison.rows` (rebuilt, so the VOLUME row's winner is computed on the priced sizes), and the legacy alias (a new list; a changed entry is a shallow copy with its `category_profile` rebuilt).
  - It is kept when it names only the priced size (3 percent tolerance, so 3.4 oz stays), names none, is missing or is not text.
- **The INC-P2 stamp** (`_p2_stamp_size`, under `ENABLE_PRICE_NOT_LOST`) keeps a valid size_ml the price already carries, and per_ml follows it. No live price dict carries one today.
- **No side effects.**
  - New dicts and lists only: `product_data` is never written, so scoring, the KB tail, the caches and the model text keep today's input.
  - The pass runs at the end of the build. Any fault in it ships the switch-off body with one WARNING (plain words: INC-SZ1 priced size pass skipped).
- **Files:** `app/services/price_service.py`, `app/services/response_builder.py`, one CLAUDE.md block, and the new `tests/test_inc_sz1_priced_size.py`.

## Tests and measures
- **RED at the base** (main 29493eae): the 7 new rows failed, each on an AssertionError only, and 22 pin nodes passed:
  - switch-off identity in seven spellings against the base digests;
  - shapes that stay unchanged;
  - no size on a pending price;
  - product_data untouched;
  - a fault ships the off body;
  - INC-RT1's reader gives each row's size;
  - the SSE entry builder;
  - the INC-P2 stamp with the switch off.
- **At the head:** the unit file gives 36 passed. Three GREEN rows and the adversary's four pins kill seven mutants that the RED file missed.
- **Neighbour set:** 127 test files that call the build or the size helpers, or read these files, run in one process: 8,372 passed. Four fail the same way at main on this Windows checkout: two old personalization RED rows and two fixture-shape checks.
- **At the merge of main b371d5a4:** the unit, INC-RT1, INC-P2 and NS1 files give 1,151 passed.
- **Walk:** 23,232 cells (2 categories, 4 mixes of `ENABLE_PRICE_NOT_LOST`, `ENABLE_RESULT_TEXT_TRUTH` and `ENABLE_SPEC_SIZE_NO_WINNER`, 2,904 pairs).
  - Switch off: byte-identical to main in all.
  - Switch on: 0 wrong against a hand-written oracle, and product_data identical.
- **Mutants:** 25, of which 23 are killed. The other 2 behave like the real code on every hermetic input: a forced-off stash choice, and overwriting a carried size that already equals the reader's answer.
- **The client:** no client test reads these files by path. The app only displays the VOLUME value.

## Review
One adversary on the whole unit: SOUND_WITH_LIMITS, with no blocking and no major finding.
- Switch off is byte-identical to main in 1,248 more cells: the store label in English and Arabic, the exact gate, KB first serve, field status and JSON-LD rating.
- With the switch on, no copy shows a wrong size outside the ruled title-first limit. This includes restored and held INC-P2 sides, KB prices, and one- and three-product builds.
- Its four test gaps are closed by its own pins, and its wording points are fixed in CLAUDE.md (ruling ORCH-SZ1-B).

## Stated limits
- **Title first (ruled):** the reader is title first. A title that names one size while the shown variant is another gives that wrong size. The PRICE_OUTCOME line and INC-RT1's text rule already read the same size today. Reading the variant label first is a later step.
- **Unknown size (ruled):** a shown price whose size is unknown (no size, or several in the title) keeps today's VOLUME value.
- **Units the rule does not read:**
  - Arabic unit words ("50 مل") and shared-unit lists ("30/50/100 ml") are not rewritten;
  - "50ml per bottle" counts as no size.
- **No URL:** a shown price with no URL gets size_ml. The INC-P2 stamp withholds it there, and `metadata.pair_price_sizes` keeps its own reading.
- **Field status:** with `ENABLE_FIELD_STATUS_METADATA` on, the field status can say "size unknown" beside a sized price (the INC-P2 stamp does the same today).
- **Debug only:** with `DEBUG_STAGE_TIMINGS` on, `_stage_timings_ms` ships on a changed alias entry.
- **Marker walk:** the pass runs after the inference-marker walk. It builds only from data the walk already cleaned, so nothing leaks today.
- **Unchanged parts:**
  - the model text (INC-RT1's W2 rule drops a wrong size);
  - scores and the spec-row winner rule (the VOLUME row's values change);
  - stored KB rows;
  - other size keys (`volume_ml`, `size`);
  - the SSE `prices` entries with `ENABLE_PRICE_NOT_LOST` off. With it on, they follow the stamp, as the complete body does.
- **No log line:** the pass writes no log line of its own, so the window is read on the phone.
- **Next app update:** the INC-C1a size label will draw the size beside every shown fragrance price whose size is known, even with `ENABLE_PRICE_NOT_LOST` off.
- A hermetic count is not the production proof.

## Deploy
A merge deploys `web` only. No job's watch patterns name `price_service.py`, `response_builder.py`, `CLAUDE.md` or the new test file.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
