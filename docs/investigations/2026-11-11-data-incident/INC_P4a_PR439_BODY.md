ENABLE_KB_INGEST stays unset on web, so merging changes nothing for users. The store gate runs only inside the knowledge-base ingest job, which that switch keeps off. No new switch, no migration and no serve path change.

## What

INC-P4a adds a store gate to the live knowledge-base writer in `app/services/kb_ingest.py`.

**The gate.** Before any row of a product is written, `kb_ingest.store_refusal` returns the first reason its price may not become a kb_offers row. The reasons, in order: vendor_brand, cached, not_own_read, estimate, not_bhd, converted, listing_url, foreign_market, marketplace, copy, size, display, and the job-level shared_listing.

**What is stored.** An offer is stored only when all hold:
- It is our own read in this run of a shop's page or platform API (page_scrape, page_scrape_jsonld or one of five platform APIs).
- The price is in BHD, with no other original currency.
- The link is a product page on a host with Bahrain evidence.
- The seller is not a marketplace seller, and the title is not a copy title.
- The listing has one ml size of its own.
- The display check would show the price.

If a shop's own name was stored as the brand, the product writes no row.

**Keys, titles, stock.** The variant and the offer stay keyed by the size label, as before; the title takes part only in the size check. The gate reads a listing's `title`, or its `name` when there is no title (the generic page reader writes only `name`). Stock is not judged: an out-of-stock read is stored with in_stock false, as before.

The gate only refuses: the writer stored every offer and variant row it stores before. The job's INFO line gains refused, refused_base and refused_<reason>, all integers.

**The cache-mark snapshot (B1).** The response builder swaps each price for its public view, which drops every key starting with an underscore, before the ingest tail reads the prices. Without the cache marks, the gate refused every live price as cached. The fix:
- At both success exits (REST and stream), a new statement reads the marks just before the build.
- `kb_ingest.cache_marks` reads ENABLE_KB_INGEST first and returns None when it is off. Otherwise it deep-copies `_cached`, `_cache_source` and `_seen_at` of the two prices.
- `_kb_ingest_tail` and `build_job` take the marks as a new optional keyword and put them back into the projected price only.
- No existing statement is rewritten, and no key reaches any response.

## Rulings

- **ORCH-P4A-A.** The shop reader stays out of this unit. shopify_json is refused until a read-time mark exists, and local_bhd until an own-read mark exists. The doubtful-mark column comes later, so there is no migration here. There is no new switch. The gate must only refuse and must be byte-identical with the switch unset, and this body states what each reason could refuse on stored rows.
- **ORCH-P4A-B.** No first-party seller list is added; the limit is stated below.
- **ORCH-P4A-C.** The build's proof runs were accepted at their expected results, then one adversary read the gate's callers with ENABLE_KB_INGEST on and ENABLE_KB_FIRST_SERVE off and on.
- **ORCH-P4A-D.** The build was accepted with its local line-end failures; the title-size key was allowed on conditions the adversary later answered (M1); M18 stays a stated limit.
- **ORCH-P4A-E.** The adversary's B1, M1, M2 and M3 are fixed, each with a failing row first. Its ten minor findings are stated limits.

## Tests

**The new file.** `tests/test_inc_p4a_store_gate.py` has 98 nodes, all passing at the head. At main, 53 fail (each on an assertion) and 45 pass; FIX1's five nodes hold base's behaviour except M2. The build's 94 nodes ran at main (53 failed, 41 passed); FIX1's base counts are derived from the adversary's base runs.

**Rows first, twice.**
- The RED commit, at main: 52 failed, each on an assertion, and 41 passed. At the build head, all passed.
- The FIX1 rows commit, at the build head: exactly the four new rows failed, each on an assertion, and 94 passed. At the final head, all 98 passed.

**Seven re-based nodes.** Each expected an offer from a shop on an .example.com host with no Bahrain evidence. The gate refuses that as foreign_market, the same shape as RED row F2. The nodes:
- `tests/test_s81_s17_kb_ingest.py`: test_S11_confidence_gates[high], test_S12_offer_allowed and test_S13_re_observation_is_one_update.
- `tests/test_s81_g3_gate_rows.py`: the three parameters of test_g3_gr1_offer_reobservation_amount_normalised.
- `tests/test_s81_s18_kb_first_serve.py`: test_p4_g3_offer_written_for_live_price.

Each moves its shop and robots record to a .bh twin. The assertions are unchanged, except the host and link names in the last one. test_r19 is untouched.

**Neighbour sets, one process each.** The build's 19 files gave 2061 passed and 7 failed. FIX1's 265 files (the kb files, every reader of structured_comparison_service, kb_ingest or CLAUDE.md, and the source-scanning pins) gave 14,756 passed, 15 failed, 12 skipped, 34 deselected and 36 xfailed.

Every failure is a line-end failure of the local Windows checkout (core.autocrlf true). These tests read a committed file's bytes and find a carriage return, or hash a CRLF copy: test_r35_fixtures, test_r06_production_lexicon_content, five test_s16_r27_hygiene_of_g2_files, test_r2_table_shape, test_r15_hygiene, test_b02_one_transaction_ascii_lf and five test_p1_flag_off_golden. The committed files are LF, each test fails on main on the same machine, and CI checks out LF.

**Switch walk.** Base against head, in 128 cells (every on/off mix of seven switches): no violation. Head stores a subset of base's offers on the full observation key and the same variant rows (the vendor-brand product writes none), and in the production-like cells refuses every RED shape with its own reason.

**Mutants.** Of the build's 18 gate mutants, 16 were killed; M17 was killed later and is moot now that the variant key is base's again; M18, a belt, survives.

## Review

One adversary read head ccd8d31c and returned NOT_READY: one blocking finding, three major and ten minor.

- **B1 (blocking).** At the real exits the cache marks were gone before the gate read them. Every live price was refused as cached, and the live writer stored nothing.
- **M1.** Keyed by the title's size, a stored row could reach a user through the knowledge-base first serve, at a size where base served none or another price.
- **M2.** On a generic page_scrape row the listing identity sits under `name`, so the copy, size and display checks were blind.
- **M3.** An out-of-stock re-read was refused. A stored in-stock row was never updated and could be served stale.

FIX1 committed four failing rows first, with a pin that the compare body is byte-identical with ENABLE_KB_INGEST unset and set, then one commit per fix (see What).

**The ten minors are stated limits:** shared-listing links are not canonicalised for a trailing slash, path case or float noise; five looser boundaries are unpinned; the job line's refused count misses builder-refused candidates; the product-page check excludes only listing, search and category links; a refused listing's image and review rows are written, as before; two noon edge cases; a size above 5000 ml is keyed sizeless, as before.

DELTA RE-READ: SOUND. Through the real REST and stream exits with ENABLE_KB_INGEST on and ENABLE_KB_FIRST_SERVE off and on, B1, M1 and M2 are fixed. The serve probes give identical stores and served prices to main. Response bodies are byte-identical with ENABLE_KB_INGEST unset and set. The 128-cell walk shows no head-only offer or variant row. Switch-off identity holds. Two notes, neither a regression against main: (N1) through the real exits an out-of-stock read is pended before the ingest tail, at main as here, so a stored in-stock row is not moved by it; (N2) when this gate refuses the newest read, the product card serves an older row that main also stores (a matter for the card query, not this unit).

## Stated limits

- **L1.** shopify_json and local_bhd prices are refused until each carries its mark (a read-time mark, an own-read mark).
- **L2.** noon's own seller label is not verified, and there is no first-party seller list, so noon prices may be refused.
- **Title-only size.** A listing whose only size is in its title is stored on the sizeless variant, as base stores it.
- **Read time.** captured_at, first_seen and last_seen are the compare's exit time, not the page fetch time.
- **One price on two sizes.** Refused within one job only; across runs the case is the shop reader's rows, outside this unit.
- **X1 with the exact gate off.** With ENABLE_EXACT_PRICE_GATE off (on by default), a listing that is not the exact product is stored as before: the display check follows is_price_showable.
- **M18.** The `_seen_at` belt has no row of its own.
- **field_status.** It still reads the stripped prices; a change would alter a response value between ENABLE_KB_INGEST unset and set when ENABLE_FIELD_STATUS_METADATA is on.
- **Tester or decant under name.** While ENABLE_SHOWABLE_NAME_IDENTITY is off, a tester or decant named only under `name` is stored, as the live display shows it.
- **L8 counts.** ENABLE_KB_INGEST is unset on web, so no stored row came through the live writer, and the gate changes none of today's rows.
  - On the shop reader's rows, a read could count five reasons: not_bhd, listing_url, foreign_market, vendor_brand (without the house list) and shared_listing (across runs).
  - It cannot count the other eight: cached, not_own_read, estimate, converted, marketplace, copy, size and display. No stored column holds the method, the cache mark, the estimate flag, the original currency, the seller or the listing title.

## Deploy

Read with git show at main 89592d1b:

- **Web.** `railway.json` (uvicorn app.main:app) has no watch patterns, so any merge deploys web.
- **Jobs.** No job service deploys. The nine job configs (railway.feedwalker, judge, kbcoverage, kbenrich, kbseed, learning, pdpdiscovery, robots and warmer .json) each watch only their own script, `scripts/kb_seed_common.py` and their own config. Two also watch app files: the judge watches `app/services/compare_runs.py`, and robots watches the robots registry files. None of these matches a changed file.
- **Changed files.** CLAUDE.md, `app/services/kb_ingest.py`, `app/services/structured_comparison_service.py` and four test files.
- **Other configs.** `landing/railway.toml` and `backend/railway.json` set no watch patterns, and this branch changes nothing under `landing/` or `backend/`.

A merge deploys web only.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
