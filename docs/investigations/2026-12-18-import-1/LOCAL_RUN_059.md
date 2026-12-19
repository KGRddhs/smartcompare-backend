# Migration 059: the run on a throwaway local PostgreSQL

Every line below is one step: its ID, who runs it, the statement, then EXPECTED. The operator's
helper runs the steps in this order before the sitting, each with its exact text kept beside the
run, and writes PASS or FAIL for each ID in the Results table. A step is one call of the
command-line client that stops at its first error; every step is its own connection, so nothing
of one step (a SET ROLE, an open transaction) reaches the next, and an open transaction is
rolled back when its connection ends.

## What is run, where

- A throwaway PostgreSQL cluster made only for this run from server programs that already stand
  on the machine (nothing is installed), listening on the loopback address only, and removed
  after the run. No address of any server is written here.
- production runs PostgreSQL 17; this run records the version it ran on (the line
  "Server version:" under Results).
- Invented rows only (testhouse, ember-nine, quiet-harbour, ember_owner, ember_reader,
  ember_super; hosts under example.test, and the stop key of the import). Nothing from
  production. Every uuid is made by the server's gen_random_uuid(), never typed.
- The real migrations/045_kb_core.sql, 052_kb_brands.sql and 056_ck0a_safe_ground.sql run
  first, whole and unedited: no stand-in for any of them.
- Roles of a step: "sitting" is a connection of sitting_owner, the role that applies the files;
  "superuser" is a connection of cluster_super; "service_role", "anon" and "authenticated" are
  a connection of cluster_super that runs SET ROLE to that role first (those roles cannot log
  in). Any other role is used through SET ROLE written in the step itself.
- For a refusal the helper writes the SQLSTATE seen beside the ID. For a rows step that passes,
  the third cell stays empty.

## What must exist before U01

U01 is the first apply; L01 is the first step.

Made by the helper before the first step:
- cluster_super: the cluster's first role, a superuser that bypasses row security.
- sitting_owner: LOGIN, CREATEROLE, no SUPERUSER, no BYPASSRLS. It applies 045, 052, 056 and
  059, as the owner of the project applies the file at the sitting (as the project's owner role,
  not as a superuser).
- The database local_run_059, owned by sitting_owner.
Made by the steps of Setup: the roles anon, authenticated (NOLOGIN) and service_role (NOLOGIN
BYPASSRLS); default privileges of sitting_owner in schema public that give all three every right
on new tables (L01) and on new functions (L07), so that a lost REVOKE shows; USAGE on schema
public for the three; the real 045, 052 and 056.

## Setup

- L01 (superuser) `CREATE ROLE anon NOLOGIN;` `CREATE ROLE authenticated NOLOGIN;` `CREATE ROLE service_role NOLOGIN BYPASSRLS;` `ALTER DEFAULT PRIVILEGES FOR ROLE sitting_owner IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated, service_role;` `GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;`: EXPECTED no error.
- L06 (superuser) `CREATE ROLE ember_owner NOLOGIN NOBYPASSRLS;` `GRANT CREATE ON SCHEMA public TO ember_owner;` `CREATE ROLE ember_reader NOLOGIN;` `CREATE ROLE ember_super NOLOGIN SUPERUSER NOBYPASSRLS;`: EXPECTED no error.
- G01 (sitting; roles only, before 045) the 059 up file whole: EXPECTED "059 guard: public.kb_products or public.kb_offers is missing (045 first)", P0001; nothing created.
- L02 (sitting) migrations/045_kb_core.sql whole, unedited: EXPECTED COMMIT.
- L03 (sitting) migrations/052_kb_brands.sql whole: EXPECTED COMMIT.
- L04 (sitting) migrations/056_ck0a_safe_ground.sql whole: EXPECTED COMMIT.
- L07 (superuser) `ALTER DEFAULT PRIVILEGES FOR ROLE sitting_owner IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon, authenticated, service_role;`: EXPECTED no error.
- K0 (sitting) the check APPLY_059_CHECK.sql: EXPECTED it runs whole with no error (the BEFORE answers of its header).
- K0r (sitting) one SELECT of the BEFORE facts (server 150000 or later; kb_products and kb_offers present; kb_import_ relations; kb_import_ functions of schema public (K05's count); foreign keys into kb_* tables; grantees of kb_products other than its owner and service_role; K16's readable for sitting_owner): EXPECTED t, t, t, 0, 0, 14, 0, t.
- G04 (superuser) `SET ROLE ember_owner;` then the up file whole (ember_owner is the role that is neither the owner of kb_offers nor marked to bypass row security): EXPECTED "059 guard: the sitting role would read kb_offers through its row security (an empty read)", P0001; nothing created.
- G04k (superuser) K16 for ember_owner (rolbypassrls, member of the owner of kb_offers, relforcerowsecurity, readable) and the count of kb_import_ relations: EXPECTED f, f, f, f, 0.
- G04c (superuser) `ALTER TABLE public.kb_offers FORCE ROW LEVEL SECURITY;` `SET ROLE ember_super;` then the up file whole (a superuser that is not marked to bypass row security, with FORCE ROW LEVEL SECURITY on kb_offers): EXPECTED "059 guard: the sitting role would read kb_offers through its row security (an empty read)", P0001. The clause that decides: rolbypassrls is false, and "member of the owner AND NOT forced" is false under FORCE ROW LEVEL SECURITY (a superuser counts as a member of every role). What it means: the guard refuses such a superuser although a superuser reads every row in any case; it errs on the closed side, and it does not concern the sitting while K16 reads readable true. This step refuses while the text stands as it is; a change of the guard changes this step first.
- G04d (superuser) `ALTER TABLE public.kb_offers NO FORCE ROW LEVEL SECURITY;` then relforcerowsecurity of kb_offers and the count of kb_import_ relations: EXPECTED f, 0.

## Up

- U01 (sitting) the 059 up file whole: EXPECTED COMMIT.
- K1 (sitting) the check: EXPECTED it runs whole with no error (the AFTER answers of its header; K07 names all 26 constraints, kb_import_bodies_pkey, kb_import_throttles_pkey and kb_import_lease_pkey among them).
- K1r (sitting) one SELECT of the AFTER facts: tables with row security on, policies, kb_import_ functions, definer functions, constraints of kind p, c, u and f, indexes of the five tables, foreign keys into kb_* tables, and the ACL entries of every grantee other than the owner on the tables, their columns and the functions: EXPECTED 5, 0, 6, 5, 71, 12, 14, 5, 67, 6.
- L05 (sitting) the REAL 056 up file again: EXPECTED COMMIT.
- L05k (sitting) foreign keys into kb_* tables: EXPECTED 14.
- G02 (sitting) THE UP FILE AGAIN (no change): EXPECTED "059 guard: already present: public.kb_import_records, ..." (the five tables), P0001; nothing changed.
- G03a (superuser) drop the six functions and the five tables; then ONLY `CREATE TABLE public.kb_import_lease (x int);`: EXPECTED no error.
- G03 (sitting) the up file (a different definition stands under one name): EXPECTED "059 guard: already present: public.kb_import_lease (059 is applied once; read the check file)", P0001.
- G03b (superuser) `DROP TABLE public.kb_import_lease;`: EXPECTED no error.
- U01b (sitting) the up file: EXPECTED COMMIT.

## Rows that must be TAKEN

As the superuser, one INSERT each (INSERT 0 1). In kb_import_records every row has observed_at and judged_at now(), line_no 1, record_version 1, record_sha256 `rpad('<code>', 64, '0')` (an invented code of four hex characters), sighting `repeat('b', 64)`, file_sha256 `repeat('c', 64)`, host 'testhouse.example.test', category 'perfume', judge_version 'j1', unless named. "Written" means write_state 'written' with merchant_id, product_id, variant_id and offers_written; its offer ids are gen_random_uuid() and its offer_stamp now(). T28 to T32 take the boundary values, each row that just fits a bound: each runs inside `BEGIN;` ... `ROLLBACK;`, reads its row back, and leaves nothing, so no later count moves.
- T01 held method_unknown, merchant_id 'testhouse.example.test', the ids null: EXPECTED INSERT 0 1.
- T02 accepted (level_a, A, high), written, product id 'fragrances|testhouse|ember-nine|-', variant id that + '|100', merchant_id 'testhouse.example.test', offers_written 1, offer_id_a and offer_stamp: EXPECTED INSERT 0 1.
- T03 accepted makeup row (level_b, B, medium), written, product id 'makeup|testhouse|ember-nine|foundation', variant id that + '|c:220|30ml|-|retail', merchant_id 'quiet-harbour.example.test', offers_written 2 with two distinct offer ids and the stamp: EXPECTED INSERT 0 1.
- T04 accepted (level_c, C, low), builder_refused, the ids null: EXPECTED INSERT 0 1.
- T05 skipped own_reader: EXPECTED INSERT 0 1.
- T06 refused robots_disallow, stricter true: EXPECTED INSERT 0 1.
- T07 a held row with record_version 2, and its body (2, the same key, '{"version": 2}'): EXPECTED INSERT 0 1 twice.
- T08 accepted, unwritten, group_holds 'axis_missing' with group_at now(): EXPECTED INSERT 0 1.
- T09 held form_unknown: EXPECTED INSERT 0 1.
- T10 a closing: host 'testhouse.example.test', host_form 'row', opened_by 'record', first_answer '403', opened_at an hour ago, file `repeat('c', 64)`, cleared_at null: EXPECTED INSERT 0 1.
- T11 accepted, written with offers_written 0 and no offer ids (its pair stood), variant + '|30': EXPECTED INSERT 0 1.
- T12 held with the reason 'a_category_word' (format only): EXPECTED INSERT 0 1.
- T13 accepted, group_holds 'axis_missing key_conflict' with group_at: EXPECTED INSERT 0 1.
- T14 written with one offer id (variant + '|50'), then `UPDATE ... SET write_state = 'withdrawn', withdrawn_at = now()`, then its write_state and whether its offer id and product id stand: EXPECTED withdrawn, t, t (the ids kept).
- T15 the body of T01 (1, its key, '{"version": 1}'): EXPECTED INSERT 0 1.
- T16 a closing: host 'quiet-harbour.example.test', host_form 'source', opened_by 'refusal_line', first_answer '403': EXPECTED INSERT 0 1.
- T17 a throttle span with collector_name null and run_id null, first mark 2026-12-01 10:00 UTC, in two files (`repeat('c', 64)` and `repeat('d', 64)`): EXPECTED INSERT 0 1 twice.
- T18 a written makeup row (product id 'makeup|testhouse|quiet-harbour|serum') whose variant id has 250 three-byte characters past its product id (`repeat(chr(8364), 250)`, 750 octets): EXPECTED INSERT 0 1 (its index entry over 750 bytes).
- T19 two spans of one run and file (collector 'ember-nine', run 'run-one') with different first marks: EXPECTED INSERT 0 1 twice.
- T21 a closing with opened_at null, opened_by 'record', first_answer 'refusals_before': EXPECTED INSERT 0 1.
- T22 the stop closing: host 'stop.import.invalid', host_form 'stop', opened_by 'overflow', first_answer 'overflow', opened_at null: EXPECTED INSERT 0 1.
- T23 a closing opened_by 'bad_line', first_answer 'bad_line', host 'ember-nine.example.test': EXPECTED INSERT 0 1.
- T24 a written row whose product id 'ab|c' has a short first part, variant id 'ab|c|1' (format only, no category coupling): EXPECTED INSERT 0 1.
- T25 written with two offer ids (variant + '|75'), then set to 'replaced' with withdrawn_at, then its write_state and its two offer ids: EXPECTED replaced, t, t (the offer ids kept).
- T26 a take-down closing: host_form 'row', opened_by 'takedown', first_answer 'takedown', opened_at null: EXPECTED INSERT 0 1.
- T27 a held row, then `UPDATE` to accepted (level_b), written, offers_written 0, no offer ids: EXPECTED accepted, written, 0, t (UPDATE 1).
- T28 a held row with line_no 3000000 (the highest the CHECK allows), refusal 'closing' and method 'open_page', then its line_no, refusal and method; rolled back: EXPECTED 3000000, closing, open_page.
- T29 a held row with a collector_name of 64 characters (`repeat('x', 64)`) and a run_id of 64 characters (`repeat('r', 64)`), then their lengths; rolled back: EXPECTED 64, 64.
- T30 a written row whose variant id has 256 characters past its product id and the bar (`repeat('x', 256)`), then that length; rolled back: EXPECTED 256.
- T31 an accepted row with eight group words ('axis_missing' eight times) and group_at, then the number of words; rolled back: EXPECTED 8.
- T32 a lease row of exactly 24 hours (`now() + interval '24 hours'`, holder 'run-cccc3333'), then whether its span is 24 hours; rolled back (a lease left held would stop the take of P16): EXPECTED t.

## Rows that must be REFUSED

As the superuser. Each breaks the ONE constraint named beside it, unless two names are written (then either may be reported). EXPECTED the error with its SQLSTATE (23514 unless named); the helper writes the SQLSTATE and the name seen. A column CHECK carries the server's own name, table_column_check. At the end of each line, its taken twin: the step whose row fits the same constraint and is taken.
- R01 T01's row again: kb_import_records_pkey, 23505; taken twin: T01.
- R02 a record_sha256 of 63 characters: kb_import_records_record_sha256_check; taken twin: T01.
- R03 a sighting with an upper-case letter: kb_import_records_sighting_check; taken twin: T01.
- R04 record_version 3: kb_import_records_record_version_check; taken twin: T07.
- R06 a body whose record is a JSON array: kb_import_bodies_record_check (kb_import_bodies_version_in_record fails too); taken twin: T15.
- R07 host '': kb_import_records_host_check; taken twin: T01.
- R08 category 'Perfume': kb_import_records_category_check; taken twin: T01.
- R09 method 'Scrape': kb_import_records_method_check; taken twin: T28.
- R10 collector_name of 65 characters: kb_import_records_collector_name_check; taken twin: T29.
- R11 run_id '': kb_import_records_run_id_check; taken twin: T29.
- R13 line_no 3000001 (refused inside a DO block that raises if it is taken) and line_no 0: kb_import_records_line_no_check; taken twin: T28.
- R14 refusal 'blocked': kb_import_records_refusal_check; taken twin: T28.
- R15 state 'pending' with reason level_a: kb_import_records_state_check or kb_import_records_state_reason; taken twin: T01.
- R16 reason 'Form_unknown' (format): kb_import_records_reason_check; taken twin: T09.
- R17 held with own_reader: kb_import_records_state_reason; taken twin: T05.
- R17b skipped with level_a: kb_import_records_state_reason; taken twin: T02.
- R17c refused with terms_not_read: kb_import_records_state_reason; taken twin: T06.
- R17d accepted with host_closed (level A): kb_import_records_level_matches is the name reported (the server tests a table's CHECK constraints in name order); kb_import_records_state_reason fails too; taken twin: T02.
- R18 accepted with level null: kb_import_records_level_only_accepted; taken twin: T02.
- R19 level A with reason level_b: kb_import_records_level_matches; taken twin: T03.
- R20 accepted with confidence null: kb_import_records_confidence_only_accepted; taken twin: T02.
- R21 stricter on host_closed: kb_import_records_stricter_reason; taken twin: T06.
- R22 write_state written on a held row with the ids set: kb_import_records_write_only_accepted; taken twin: T02.
- R23 written with the ids null: kb_import_records_ids_only_stored; taken twin: T02.
- R23b the ids set with builder_refused: kb_import_records_ids_only_stored; taken twin: T04.
- R23c builder_refused with product_id only: kb_import_records_ids_only_stored; taken twin: T04.
- R23d a held row with product_id only: kb_import_records_ids_only_stored; taken twin: T01.
- R23e written with the ids set and merchant_id null: kb_import_records_ids_only_stored; taken twin: T02.
- R24 a product id whose first part is 'Fragrances' (a capital): kb_import_records_id_prefix; taken twin: T02.
- R24b a product id whose first part is '9x': kb_import_records_id_prefix; taken twin: T24.
- R25 a variant id that does not extend its product id: kb_import_records_variant_extends_product; taken twin: T02.
- R25b a variant id with a suffix of 257 characters past its product id and the bar: kb_import_records_variant_extends_product; taken twin: T30.
- R26 group_holds on a held row: kb_import_records_group_only_unwritten; taken twin: T08.
- R26' group_holds on a written row: kb_import_records_group_only_unwritten; taken twin: T08.
- R26a nine group words: kb_import_records_group_holds_check; taken twin: T31.
- R26b 'axis_missing  key_conflict' (two spaces): kb_import_records_group_holds_check; taken twin: T13.
- R26c 'Axis': kb_import_records_group_holds_check; taken twin: T08.
- R27 group_holds without group_at: kb_import_records_group_time; taken twin: T08.
- R28 a product_id of 2 characters: kb_import_records_product_id_check; taken twin: T24.
- R29 judge_version 'v1': kb_import_records_judge_version_check; taken twin: T01.
- R30 judged_at null: not-null, 23502; taken twin: T01.
- R31 T10's key (host and opened_sha256) again, in another file: kb_import_host_closings_pkey, 23505; taken twin: T10.
- R32 an opened_sha256 of 63 characters: kb_import_host_closings_opened_sha256_check; taken twin: T10.
- R33 cleared_at one day before created_at, with clear_ruling set: kb_import_host_closings_cleared_after; taken twin: N05.
- R34 offers_written 3 (with two offer ids): kb_import_records_offers_written_check; taken twin: T03.
- R35 merchant_id 'Shop.example.test': kb_import_records_merchant_id_check; taken twin: T01.
- R36 an accepted row with refusal 'closing': kb_import_records_refusal_never_accepted; taken twin: T28.
- R37 withdrawn with withdrawn_at null: kb_import_records_withdrawn_time; taken twin: T14.
- R37b withdrawn_at on a written row: kb_import_records_withdrawn_time; taken twin: T02.
- R38 a product_id of 300 characters, 297 of them three-byte (894 octets), is TAKEN, then one of 400 (1,194 octets): kb_import_records_product_id_check; taken twin: its own first row.
- R38b a variant_id of 1,537 octets (the bar and 211 three-byte characters past a product id of 903 octets): kb_import_records_variant_id_check; taken twin: T18.
- R39 a body with "version": 2.0 and record_version 2: kb_import_bodies_version_in_record; taken twin: T07.
- R39b a body with "version": "1" and record_version 1: kb_import_bodies_version_in_record; taken twin: T15.
- R39c a body with no "version" key: kb_import_bodies_version_in_record; taken twin: T15.
- R39d a body with "version": 2 and record_version 1: kb_import_bodies_version_in_record; taken twin: T15.
- R40 clear_ruling set and cleared_at null: kb_import_host_closings_cleared_together; taken twin: N05.
- R41 a second closing of T10's host and file: kb_import_host_closings_one_per_file, 23505; taken twin: T16.
- R42 a closing host 'Shop.example.test': kb_import_host_closings_host_check; taken twin: T10.
- R43 last_marked_at an hour before marked_at: kb_import_throttles_marks_ordered; taken twin: T17.
- R44 a lease row 'other' (refused inside a DO block) and a lease of 25 hours: kb_import_lease_span; taken twin: T32.
- R45 T17's first span again (another marked_sha256): kb_import_throttles_one_per_span, 23505; taken twin: T19.
- R46 host_form 'all' (refused inside a DO block) and opened_by 'guess': kb_import_host_closings_opened_by_check; taken twin: T16.
- R47 offers_written 1 with offer_id_a null: kb_import_records_offer_ids; taken twin: T02.
- R47b offers_written 2 with offer_id_b null: kb_import_records_offer_ids; taken twin: T03.
- R47c offers_written 2 with offer_id_b equal to offer_id_a (one value of gen_random_uuid()): kb_import_records_offer_ids; taken twin: T03.
- R47d offer_stamp set with both ids null (offers_written 0): kb_import_records_offer_ids; taken twin: T11.
- R47e offers_written 0 with offer_id_a set: kb_import_records_offer_ids; taken twin: T11.
- R47f offers_written 1 with offer_id_a set and offer_stamp null: kb_import_records_offer_ids; taken twin: T02.
- R47g builder_refused (offers_written null) with offer_id_a set: kb_import_records_offer_ids; taken twin: T04.
- R48 'replaced' with withdrawn_at null: kb_import_records_withdrawn_time; taken twin: T25.
- R49 write_state 'gone': kb_import_records_write_state_check; taken twin: T02.

## Roles

As service_role unless named. "Refused" means 42501 (permission denied). A DO block that tries several statements raises unless every one of them is refused with 42501. P01 and P02 are one step per role: each tries SELECT, INSERT, UPDATE, DELETE and TRUNCATE on each of the five tables. Together, the steps of this section use once each right the file gives service_role and try once each right of SELECT, INSERT, UPDATE, DELETE and TRUNCATE it withholds; P29 reads the table rights no statement tries.
- P01 (anon) SELECT, INSERT, UPDATE, DELETE and TRUNCATE on each of the five tables, 25 statements in a DO block: EXPECTED each refused, 42501; the block ends with no error.
- P02 (authenticated) the same 25 statements in a DO block: EXPECTED each refused, 42501.
- P03 UPDATE record_sha256 of T01: EXPECTED 42501.
- P04 UPDATE host of T01: EXPECTED 42501.
- P05 UPDATE state, reason, judged_at of T01 (to held robots_not_read) RETURNING state, reason: EXPECTED UPDATE 1: held, robots_not_read.
- P06 DELETE and TRUNCATE on each table, in a DO block: EXPECTED each refused, 42501.
- P07 an INSERT of a records row naming created_at: EXPECTED 42501.
- P08 an INSERT naming withdrawn_at: EXPECTED 42501.
- P09 `SELECT has_table_privilege('service_role', 'public.kb_import_records', 'UPDATE');`: EXPECTED f.
- P10 an INSERT of T02's record_sha256 with ON CONFLICT (record_sha256) DO NOTHING, its returned rows counted: EXPECTED 0 (INSERT 0 0).
- P11 the pair's newest staging offer row `SELECT left(record_sha256, 4), write_state FROM public.kb_import_records WHERE variant_id = <the pair's> AND merchant_id = 'testhouse.example.test' AND offers_written > 0 ORDER BY observed_at DESC, record_sha256 DESC LIMIT 1` for T02's pair, T11's pair and T14's pair: EXPECTED T02 (written), no row, T14 (withdrawn).
- P12 an INSERT of a closing naming cleared_at: EXPECTED 42501 (no grantee makes a closing born cleared).
- P13 UPDATE cleared_at of T10: EXPECTED 42501 (no hand clear by a grantee).
- P14 UPDATE host of T10: EXPECTED 42501.
- P15 (anon) EXECUTE of each of the six functions, in a DO block: EXPECTED each refused, 42501.
- P15b (authenticated) the same: EXPECTED each refused, 42501.
- P16 take('run-aaaa1111', 600), take('run-bbbb2222', 600), renew('run-bbbb2222', 600): EXPECTED t, f, f.
- P16b the clear as 'run-bbbb2222': EXPECTED "kb_import_clear_host: the import lease is not held", P0001.
- P16c the prune as 'run-bbbb2222': EXPECTED "kb_import_prune: the import lease is not held", P0001.
- P16d give('run-aaaa1111'), take('run-bbbb2222', 600): EXPECTED t, t.
- P17 `SELECT kb_import_staging_size()` as a non-superuser: EXPECTED records above 0, bytes above 0, closings_open 6.
- P18 renew; clear('run-bbbb2222', 'example.test', 'ruling-1', now(), 5, true): EXPECTED t; 5 (T10, T16, T21, T23, T26: every open closing under example.test).
- P18a the same clear again (ruling-1): EXPECTED "kb_import_clear_host: 0 open closing(s) match, the ruling names 5", P0001 (compare and set).
- P18b a new closing on 'b.example.test', then a clear with the ruling word 'ruling-2' whose expect (2) is one more than the matching count: EXPECTED "kb_import_clear_host: 1 open closing(s) match, the ruling names 2", P0001; no cleared_at changes.
- P18c renew; the closing of P18b still open; a closing on 'c.example.test' inserted AFTER the p_seen_before passed (the created_at of P18b's closing); the clear with the ruling word 'ruling-3' and expect 1: EXPECTED t; 1; 1 (only P18b's closing); 1 (the closing on 'c.example.test' still open).
- P18d a closing on 'a.example.test', then p_subdomains false on 'example.test' with the ruling word 'ruling-4' and expect 1: EXPECTED "kb_import_clear_host: 0 open closing(s) match, the ruling names 1", P0001.
- P18e renew; the closing on 'a.example.test' still open; the clear of 'stop.import.invalid' with the ruling word 'ruling-5' and expect 1 (T22); the clear of 'example.test' with subdomains, the ruling word 'ruling-6' and expect 2; the open closings: EXPECTED t; 1; 1; 2; 0.
- P19 UPDATE offer_id_a of T02: EXPECTED 42501.
- P20 UPDATE offer_stamp of T02: EXPECTED 42501.
- P21 an INSERT of a records row naming offer_stamp and offer_id_a (offers_written 1): EXPECTED INSERT 0 1.
- P22 (superuser) invented 045 parents: three shops under example.test, the product 'fragrances|testhouse|ember-nine|-', its sizes '|100' and '|90': EXPECTED no error.
- P22b an invented 045 offer (size and shop of T02, id = T02's offer_id_a, last_seen = T02's offer_stamp), then `DELETE FROM public.kb_offers ... WHERE id = <T02's offer_id_a> AND last_seen = <T02's offer_stamp>` twice, the deleted rows counted: EXPECTED 1, then 0 (045's DELETE right of service_role).
- P23 (superuser) the same offer again, then its last_seen moved one minute by an UPDATE (a house re-observation): EXPECTED no error.
- P23b the same delete by id and stamp, and the rows with T02's offer id: EXPECTED 0 (the stamp is compared), 1 (the row stands).
- P24 `SET search_path = pg_temp, public;` renew; the prune; the size reading: EXPECTED t; 0, 0, 0, 0; t (the functions' own fixed path holds).
- P25 (superuser) 3,000 invented written rows of one shop over 1,000 pairs (100 of them replaced), `ANALYZE`, then the EXPLAIN of the import's replace update (`UPDATE public.kb_import_records SET write_state = 'replaced', withdrawn_at = now() WHERE variant_id = <one> AND merchant_id = <the shop> AND write_state = 'written' AND offers_written > 0`) and of P11's read: EXPECTED both plans name idx_kb_import_records_written (t, t).
- P26 (superuser) the EXPLAIN of the re-drive's keyset read (`... WHERE write_state IN ('withdrawn', 'replaced') AND offers_written > 0 AND record_sha256 > <k> ORDER BY record_sha256 LIMIT 500`) over the same rows, then renew and one prune call: EXPECTED the plan names idx_kb_import_records_down (t); t; 0, 0, 0, 0.
- P27 the rights given to service_role that no earlier step used, inside `BEGIN;` ... `ROLLBACK;`: an INSERT of the granted columns into kb_import_bodies, kb_import_host_closings (host 'd.example.test') and kb_import_throttles, then SELECT on each of the five tables (records present; the three new rows read back; at most one lease row): EXPECTED t, t, t, t, t; nothing stays.
- P28 the rights withheld from service_role that no earlier step tried, in a DO block: INSERT and UPDATE on kb_import_lease, UPDATE on kb_import_bodies and on kb_import_throttles, an INSERT naming created_at of kb_import_bodies, `INSERT INTO public.kb_import_throttles (created_at) VALUES (now())`, `INSERT INTO public.kb_import_host_closings (clear_ruling) VALUES ('ruling-9')` and `INSERT INTO public.kb_import_host_closings (created_at) VALUES (now())`: EXPECTED each refused, 42501 (no INSERT column list of the file names created_at or clear_ruling; the right is tested before any NOT NULL).
- P29 (superuser) one row of three counts, each the number of true answers of `has_table_privilege(<role>, 'public.' || <table>, <right>)`: service_role over the five tables and the rights REFERENCES, TRIGGER and MAINTAIN (15 values); anon over the five tables and every table right (SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN: 40 values); authenticated the same (40 values): EXPECTED 0, 0, 0 (the five REVOKE ALL lines take back the default ALL of L01, and the file grants none of these rights). MAINTAIN is a right of PostgreSQL 17 and later.

## Prune

Each step names its role. A superuser step inserts its invented rows with created_at moved back; then, in the same step, `SET ROLE service_role;`, a renew of the lease held by 'run-bbbb2222' (EXPECTED t) and `kb_import_prune('run-bbbb2222', 2, 20, 5000)`, read as unwritten, older_offer, gone_offer, bodies. A service_role step calls the prune as service_role only: the file grants EXECUTE on the prune to service_role alone.
- N01 (superuser) three offer rows of one pair at three observed times, stored one day ago, none of whose offer ids stands in kb_offers: EXPECTED 0, 2, 0, 0; the newest stays.
- N02 (superuser) a held row 3 days old and its body: EXPECTED 1, 0, 0, 1.
- N03 (superuser) the body of a row judged again to accepted with no group word: EXPECTED 0, 0, 0, 1.
- N04 (superuser) an offer row 3 days old none of whose offer ids stands in kb_offers, and one whose offer_id_a an invented 045 offer holds with its stamp: EXPECTED 0, 0, 1, 0; the second kept (with no newer row).
- N05 (superuser) a closing 400 days old, cleared with the ruling word 'ruling-8', and a span 400 days old: EXPECTED 0, 0, 0, 0; both kept (1, 1).
- N06 (service_role) p_unwritten_days 0: EXPECTED "kb_import_prune: bounds out of range", P0001.
- N06b (service_role) p_body_hours 721: EXPECTED "kb_import_prune: bounds out of range", P0001.
- N06c (service_role) p_limit 0: EXPECTED "kb_import_prune: bounds out of range", P0001.
- N07 (superuser) the body of an accepted row with group_holds, 3 hours old: EXPECTED 0, 0, 0, 0 (kept); at 21 hours: 0, 0, 0, 1.
- N08 (superuser) two offer rows of one pair, one day old, the older 'replaced' with its offer_id_a held by an invented 045 offer with its stamp: EXPECTED 0, 0, 0, 0 (kept while its offer stands); the 045 offer deleted: 0, 1, 0, 0.
- N09 (superuser) a written row 3 days old whose pair holds a HOUSE row (an invented 045 offer with another id) and none of its own ids: EXPECTED 0, 0, 1, 0 (by ids, not by pair).
- N10 (superuser) an offer row 3 days old whose offer_id_a an invented 045 offer holds with a DIFFERENT last_seen (a house re-observation moved it): EXPECTED 0, 0, 1, 0.
- N10b (superuser) the same with a newer row of its pair, both one day old: EXPECTED 0, 1, 0, 0.
- N11 (superuser) two offer rows of one pair none of whose ids stands, the older stored 1 hour ago: EXPECTED 0, 0, 0, 0; its created_at moved 13 hours back: 0, 1, 0, 0.
- P30a (sitting) `ALTER TABLE public.kb_offers FORCE ROW LEVEL SECURITY;` as the owning role, in the state N11 leaves (the written row N04 kept, 3 days old, whose offer row stands with its stamp: a prune that could not see that offer row would delete it); then relforcerowsecurity of kb_offers: EXPECTED t.
- P30 (service_role) renew; then `kb_import_prune('run-bbbb2222', 2, 20, 5000)` with row security forced on kb_offers: EXPECTED `query would be affected by row-level security policy for table "kb_offers"`, 42501 (the prune turns row security off for its own reads: its read of kb_offers stops with the server's error, and the call deletes nothing).
- P30k (sitting) `ALTER TABLE public.kb_offers NO FORCE ROW LEVEL SECURITY;` then relforcerowsecurity of kb_offers, the row N04 kept in kb_import_records, and its offer row with its stamp in kb_offers: EXPECTED f, 1, 1 (both still stand).

## Again, down, up

The rollback refuses, changing nothing, in three cases tested in this order: an open closing; any
closing row or throttle span row, open or cleared; an offer row with the import's own stamp. D00 shows
the first refusal; D05 and D06 the second alone; D07 the third alone; D01 that the second is tested
before the third; D08 the way through; D09 that the rollback stops with the server's own error, and
drops nothing, when its role reads kb_offers through row security.
- T20 (superuser) one fresh open closing on 'ember-nine.example.test': EXPECTED INSERT 0 1.
- K2 (sitting) the check: EXPECTED it runs whole with no error.
- K2r (sitting) K11 (open closings) and K15 (the import's own offer rows standing): EXPECTED 1, 1 (the offer N04 kept).
- D00 (sitting) the rollback migrations/rollback/059_import1_staging.sql: EXPECTED "059 rollback: 1 open host closing(s); save and clear them first (SITTING_059.md)", P0001.
- D00k (sitting) kb_import_ tables and functions: EXPECTED 5, 6 (every object still present).
- D00c (service_role) renew; the clear of T20's host with the ruling word 'ruling-7' and expect 1 under the lease; the open closings (K11); every clear_ruling word with its count (K14): EXPECTED t; 1; 0; ruling-1 5, ruling-3 1, ruling-5 1, ruling-6 2, ruling-7 1, ruling-8 1.
- D01 (sitting) the rollback, with cleared closings, throttle spans and the offer N04 kept standing: EXPECTED "throttle span row(s) stand; save them, then delete them as the owning role (SITTING_059.md)" (the second refusal; its counts are those of the steps above), P0001.
- D01k (sitting) kb_import_ tables and functions; foreign keys into kb_* tables: EXPECTED 5, 6; 14 (the refusal changed nothing).
- D05v (service_role) whether closing rows and throttle span rows stand, read as the role that may save them: EXPECTED t, t.
- D05a (sitting) the import's own offer rows taken down by id and stamp (`DELETE FROM public.kb_offers AS o USING public.kb_import_records AS r WHERE o.id IN (r.offer_id_a, r.offer_id_b) AND o.last_seen = r.offer_stamp;`, standing in for the job's take-down), then `DELETE FROM public.kb_import_throttles;` as the owning role; then whether closing rows stand, the open closings, the throttle spans and K15: EXPECTED t, 0, 0, 0.
- D05 (sitting) the rollback with a CLEARED closing alone: EXPECTED "closing row(s) and 0 throttle span row(s) stand; save them, then delete them as the owning role (SITTING_059.md)", P0001.
- D06a (sitting) `DELETE FROM public.kb_import_host_closings;` as the owning role; one throttle span on 'ember-nine.example.test'; then the closings, the throttle spans and K15: EXPECTED 0, 1, 0.
- D06 (sitting) the rollback with a throttle span alone: EXPECTED "059 rollback: 0 closing row(s) and 1 throttle span row(s) stand; save them, then delete them as the owning role (SITTING_059.md)", P0001.
- D07a (sitting) the span deleted; one written staging row with an offer id and its stamp, and an invented 045 offer that carries them; then the closings, the throttle spans and K15: EXPECTED 0, 0, 1.
- D07 (sitting) the rollback with a standing imported offer row alone: EXPECTED "059 rollback: 1 imported offer row(s) stand; the import job takes them down first (SITTING_059.md)", P0001.
- D09a (sitting) `ALTER TABLE public.kb_offers FORCE ROW LEVEL SECURITY;` as the owning role, in the state D07 leaves (one imported offer row stands; no closing; no span); then relforcerowsecurity of kb_offers: EXPECTED t.
- D09 (sitting) the rollback migrations/rollback/059_import1_staging.sql with row security forced on kb_offers: EXPECTED `query would be affected by row-level security policy for table "kb_offers"`, 42501 (the rollback turns row security off for its own reads: a read that row security would filter stops with an error and never counts 0; nothing is dropped).
- D09k (sitting) `ALTER TABLE public.kb_offers NO FORCE ROW LEVEL SECURITY;` then relforcerowsecurity of kb_offers, the kb_import_ tables and K15: EXPECTED f, 5, 1 (the five tables stand; the offer row still counts).
- D08a (sitting) that offer taken down by id and stamp; then the closings, the throttle spans and K15: EXPECTED 0, 0, 0.
- D08 (sitting) the rollback with the three empty (staging rows without a standing offer remain): EXPECTED COMMIT.
- D08k (sitting) kb_import_ tables and functions; foreign keys into kb_* tables: EXPECTED 0, 0; 14 (every object gone, K09 14).
- K3 (sitting) the check APPLY_059_CHECK.sql after the rollback: EXPECTED it runs whole with no error (the BEFORE answers of its header again).
- K3r (sitting) the same SELECT as K0r: EXPECTED t, t, t, 0, 0, 14, 0, t (the answers of K0r, before any apply: no kb_import_ relation and no kb_import_ function).
- D02 (sitting) the rollback again: EXPECTED COMMIT (nothing to drop).
- U03 (sitting) the up file again: EXPECTED COMMIT.
- U03k (sitting) kb_import_ tables and functions; the rows of the five tables: EXPECTED 5, 6; 0.

## Mutants

Each mutant is a copy of the up file with ONE exact change, run whole as sitting_owner; nothing is created unless named.
- D04 (sitting) the rollback first (the guard refuses every apply over present objects): EXPECTED COMMIT.
- M1 the five table REVOKE lines removed (L01's default privileges give anon rights): EXPECTED "059 assert: a role other than the owner and service_role holds a privilege on kb_import_...", P0001.
- M2 `GRANT DELETE ON TABLE public.kb_import_records TO service_role;` before the assert: EXPECTED "059 assert: service_role holds a table privilege other than SELECT: kb_import_records DELETE", P0001.
- M3 a foreign key `REFERENCES public.kb_products (id)` on product_id: EXPECTED "059 assert: kb_import_records holds a foreign key", P0001.
- M4 `GRANT UPDATE (host) ON TABLE public.kb_import_records TO service_role;` before the assert: EXPECTED "059 assert: service_role column grants differ from this file in 1 place(s)", P0001.
- M5 `GRANT SELECT (record_sha256) ON TABLE public.kb_import_records TO anon;` before the assert: EXPECTED the every-grantee raise naming kb_import_records.record_sha256, P0001.
- M6 `GRANT SELECT ON TABLE public.kb_import_records TO ember_reader;` before the assert (ember_reader made in L06): EXPECTED the every-grantee raise naming kb_import_records (every grantee, not only the named roles), P0001.
- M7 `GRANT INSERT (created_at) ON TABLE public.kb_import_records TO service_role;` before the assert: EXPECTED "059 assert: service_role column grants differ from this file in 1 place(s)", P0001.
- M8 the REVOKE ALL ON FUNCTION line of kb_import_staging_size removed: EXPECTED the every-grantee raise naming kb_import_staging_size (PUBLIC's default EXECUTE), P0001.
- M9 SECURITY DEFINER removed from kb_import_prune: EXPECTED "059 assert: function kb_import_prune is missing, doubled, or its security, search_path, grant or body differs", P0001.
- M10 `GRANT UPDATE (offer_id_a) ON TABLE public.kb_import_records TO service_role;` before the assert: EXPECTED "059 assert: service_role column grants differ from this file in 1 place(s)", P0001.
- M11 the line `  EXECUTE 'SELECT 1';` added after `GET DIAGNOSTICS v_bodies = ROW_COUNT;` in kb_import_prune: EXPECTED "059 assert: function kb_import_prune is missing, doubled, or its security, search_path, grant or body differs", P0001.
- M12 `FROM public.kb_import_bodies AS b` -> `FROM kb_import_bodies AS b` in kb_import_prune: EXPECTED COMMIT (search_path public finds it).
- M12k (sitting) K05's body_unqualified expression for kb_import_prune and for the other five: EXPECTED 1, 0 (the check proves the qualified names).
- D03 (sitting) the rollback after the mutants: EXPECTED COMMIT.
- H01 (sitting) A HALF APPLY: the up file cut before its last line `COMMIT;`, run, the connection ends: EXPECTED no error.
- H01k (sitting) kb_import_ tables and functions: EXPECTED 0, 0 (nothing of the half apply stands).
- U04 (sitting) the up file once more: EXPECTED COMMIT.
- U04k (sitting) kb_import_ tables and functions: EXPECTED 5, 6.

## What was NOT run

- The version guard below 15 (no such server).
- The hosted platform and its SQL editor.
- Any row from production.
- The time of one prune call over the rows of P25: a time on a throwaway cluster says nothing about the time of a call on the store.
- The clear's second count test (after its update, on the update's own row count): it needs a second
  connection that commits a closing between the clear's two statements; the test file pins its text.
- The lock on the staged records (held from the rollback's third count to its drops): it needs a second
  connection that writes between two statements; the test file pins its text.
- PostgreSQL 17: the run's version is the one its Results name.

## Results

Run on 19 Dec 2026, before the merge, on a throwaway local PostgreSQL made only for this run and removed
after it. A PASS on a step that must be refused means the refusal was seen with the SQLSTATE written
beside it. PASS or FAIL per ID: 227 of 227 steps came out as this page expects.

| ID | Result | SQLSTATE seen |
|---|---|---|
| L01 | PASS |  |
| L06 | PASS |  |
| G01 | PASS | P0001 |
| L02 | PASS |  |
| L03 | PASS |  |
| L04 | PASS |  |
| L07 | PASS |  |
| K0 | PASS |  |
| K0r | PASS |  |
| G04 | PASS | P0001 |
| G04k | PASS |  |
| G04c | PASS | P0001 |
| G04d | PASS |  |
| U01 | PASS |  |
| K1 | PASS |  |
| K1r | PASS |  |
| L05 | PASS |  |
| L05k | PASS |  |
| G02 | PASS | P0001 |
| G03a | PASS |  |
| G03 | PASS | P0001 |
| G03b | PASS |  |
| U01b | PASS |  |
| T01 | PASS |  |
| T02 | PASS |  |
| T03 | PASS |  |
| T04 | PASS |  |
| T05 | PASS |  |
| T06 | PASS |  |
| T07 | PASS |  |
| T08 | PASS |  |
| T09 | PASS |  |
| T10 | PASS |  |
| T11 | PASS |  |
| T12 | PASS |  |
| T13 | PASS |  |
| T14 | PASS |  |
| T15 | PASS |  |
| T16 | PASS |  |
| T17 | PASS |  |
| T18 | PASS |  |
| T19 | PASS |  |
| T21 | PASS |  |
| T22 | PASS |  |
| T23 | PASS |  |
| T24 | PASS |  |
| T25 | PASS |  |
| T26 | PASS |  |
| T27 | PASS |  |
| T28 | PASS |  |
| T29 | PASS |  |
| T30 | PASS |  |
| T31 | PASS |  |
| T32 | PASS |  |
| R01 | PASS | 23505 |
| R02 | PASS | 23514 |
| R03 | PASS | 23514 |
| R04 | PASS | 23514 |
| R06 | PASS | 23514 |
| R07 | PASS | 23514 |
| R08 | PASS | 23514 |
| R09 | PASS | 23514 |
| R10 | PASS | 23514 |
| R11 | PASS | 23514 |
| R13 | PASS | 23514 |
| R14 | PASS | 23514 |
| R15 | PASS | 23514 |
| R16 | PASS | 23514 |
| R17 | PASS | 23514 |
| R17b | PASS | 23514 |
| R17c | PASS | 23514 |
| R17d | PASS | 23514 |
| R18 | PASS | 23514 |
| R19 | PASS | 23514 |
| R20 | PASS | 23514 |
| R21 | PASS | 23514 |
| R22 | PASS | 23514 |
| R23 | PASS | 23514 |
| R23b | PASS | 23514 |
| R23c | PASS | 23514 |
| R23d | PASS | 23514 |
| R23e | PASS | 23514 |
| R24 | PASS | 23514 |
| R24b | PASS | 23514 |
| R25 | PASS | 23514 |
| R25b | PASS | 23514 |
| R26 | PASS | 23514 |
| R26' | PASS | 23514 |
| R26a | PASS | 23514 |
| R26b | PASS | 23514 |
| R26c | PASS | 23514 |
| R27 | PASS | 23514 |
| R28 | PASS | 23514 |
| R29 | PASS | 23514 |
| R30 | PASS | 23502 |
| R31 | PASS | 23505 |
| R32 | PASS | 23514 |
| R33 | PASS | 23514 |
| R34 | PASS | 23514 |
| R35 | PASS | 23514 |
| R36 | PASS | 23514 |
| R37 | PASS | 23514 |
| R37b | PASS | 23514 |
| R38 | PASS | 23514 |
| R38b | PASS | 23514 |
| R39 | PASS | 23514 |
| R39b | PASS | 23514 |
| R39c | PASS | 23514 |
| R39d | PASS | 23514 |
| R40 | PASS | 23514 |
| R41 | PASS | 23505 |
| R42 | PASS | 23514 |
| R43 | PASS | 23514 |
| R44 | PASS | 23514 |
| R45 | PASS | 23505 |
| R46 | PASS | 23514 |
| R47 | PASS | 23514 |
| R47b | PASS | 23514 |
| R47c | PASS | 23514 |
| R47d | PASS | 23514 |
| R47e | PASS | 23514 |
| R47f | PASS | 23514 |
| R47g | PASS | 23514 |
| R48 | PASS | 23514 |
| R49 | PASS | 23514 |
| P01 | PASS |  |
| P02 | PASS |  |
| P03 | PASS | 42501 |
| P04 | PASS | 42501 |
| P05 | PASS |  |
| P06 | PASS |  |
| P07 | PASS | 42501 |
| P08 | PASS | 42501 |
| P09 | PASS |  |
| P10 | PASS |  |
| P11 | PASS |  |
| P12 | PASS | 42501 |
| P13 | PASS | 42501 |
| P14 | PASS | 42501 |
| P15 | PASS |  |
| P15b | PASS |  |
| P16 | PASS |  |
| P16b | PASS | P0001 |
| P16c | PASS | P0001 |
| P16d | PASS |  |
| P17 | PASS |  |
| P18 | PASS |  |
| P18a | PASS | P0001 |
| P18b | PASS | P0001 |
| P18c | PASS |  |
| P18d | PASS | P0001 |
| P18e | PASS |  |
| P19 | PASS | 42501 |
| P20 | PASS | 42501 |
| P21 | PASS |  |
| P22 | PASS |  |
| P22b | PASS |  |
| P23 | PASS |  |
| P23b | PASS |  |
| P24 | PASS |  |
| P25 | PASS |  |
| P26 | PASS |  |
| P27 | PASS |  |
| P28 | PASS |  |
| P29 | PASS |  |
| N01 | PASS |  |
| N02 | PASS |  |
| N03 | PASS |  |
| N04 | PASS |  |
| N05 | PASS |  |
| N06 | PASS | P0001 |
| N06b | PASS | P0001 |
| N06c | PASS | P0001 |
| N07 | PASS |  |
| N08 | PASS |  |
| N09 | PASS |  |
| N10 | PASS |  |
| N10b | PASS |  |
| N11 | PASS |  |
| P30a | PASS |  |
| P30 | PASS | 42501 |
| P30k | PASS |  |
| T20 | PASS |  |
| K2 | PASS |  |
| K2r | PASS |  |
| D00 | PASS | P0001 |
| D00k | PASS |  |
| D00c | PASS |  |
| D01 | PASS | P0001 |
| D01k | PASS |  |
| D05v | PASS |  |
| D05a | PASS |  |
| D05 | PASS | P0001 |
| D06a | PASS |  |
| D06 | PASS | P0001 |
| D07a | PASS |  |
| D07 | PASS | P0001 |
| D09a | PASS |  |
| D09 | PASS | 42501 |
| D09k | PASS |  |
| D08a | PASS |  |
| D08 | PASS |  |
| D08k | PASS |  |
| K3 | PASS |  |
| K3r | PASS |  |
| D02 | PASS |  |
| U03 | PASS |  |
| U03k | PASS |  |
| D04 | PASS |  |
| M1 | PASS | P0001 |
| M2 | PASS | P0001 |
| M3 | PASS | P0001 |
| M4 | PASS | P0001 |
| M5 | PASS | P0001 |
| M6 | PASS | P0001 |
| M7 | PASS | P0001 |
| M8 | PASS | P0001 |
| M9 | PASS | P0001 |
| M10 | PASS | P0001 |
| M11 | PASS | P0001 |
| M12 | PASS |  |
| M12k | PASS |  |
| D03 | PASS |  |
| H01 | PASS |  |
| H01k | PASS |  |
| U04 | PASS |  |
| U04k | PASS |  |

Server version: PostgreSQL 18.1 (the run's own throwaway cluster; production runs PostgreSQL 17)
