# Migration 058: the run on a local PostgreSQL (the relay's helper, before the merge)

Every line below is one step: its ID, the statement, then EXPECTED. The relay's helper
runs the page line by line when the pull request is green, before the merge (the merge
waits for it), and writes PASS or FAIL for each ID in the Results table at the end. The
Results table holds that run.

## What is run, where

- A throwaway local PostgreSQL 15 or later (the helper records the version it ran on).
- Invented rows only ("testhouse", "ember-nine", "quiet-harbour" are invented words);
  nothing from production; no address of any server is written down.
- The same role (a superuser of the throwaway server) runs L01 and every file below,
  so the default privileges of L01 apply to the table the up file creates.
- For a refusal the helper writes the SQLSTATE seen beside the ID.

## What must exist before U01

- The roles anon, authenticated and service_role (service_role with BYPASSRLS). The up
  file's assert calls has_table_privilege for anon and authenticated, which raises for a
  role that does not exist.
- Default privileges in schema public that give anon, authenticated and service_role
  rights on new tables (L01), so that a lost REVOKE shows.
- USAGE on schema public for anon, authenticated and service_role (PUBLIC holds it on
  a fresh server): the role steps P01 to P04 need it.
- public.kb_products and public.kb_product_redirects: the two tables the 058 guard asks
  for.
- The function public.kb_set_updated_at(), returning trigger and setting NEW.updated_at
  to now(): the trigger of 058 needs it.

Either way is a valid run:
- A fresh server: the real files run whole, steps L01 to L04 below as written.
- A database that already holds these objects, or stand-ins the helper builds (a table
  of each name with an id column, and the function above): the helper names in the
  Results what it built or found, steps L02 to L04 are marked NOT RUN, and the guard
  steps G01 and G02 are run only where their object is truly absent (else NOT RUN, said
  so in the Results).

## Setup

- L01 the three roles: `CREATE ROLE anon NOLOGIN;` `CREATE ROLE authenticated NOLOGIN;` `CREATE ROLE service_role NOLOGIN BYPASSRLS;` (each only where it does not exist), then `ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated, service_role;` EXPECTED no error (the hosted default is UNVERIFIED (from memory)).
- G02 (roles only, before 045; else NOT RUN) the 058 up file whole: EXPECTED error "058 guard: public.kb_products is missing (045 first)", nothing created.
- L02 migrations/045_kb_core.sql whole, unedited: EXPECTED COMMIT.
- L03 migrations/052_kb_brands.sql whole: EXPECTED COMMIT.
- G01 (056 absent; else NOT RUN) the 058 up file whole: EXPECTED error "058 guard: migration 056 is not applied"; then `SELECT to_regclass('public.kb_product_keys');` EXPECTED NULL.
- L04 migrations/056_ck0a_safe_ground.sql whole, unedited: EXPECTED COMMIT.
- K0 the check APPLY_058_CHECK.sql: EXPECTED K01 true, K02 true, K03 present false; the helper records K09's value (14 with the real 056).

## Up

- U01 the 058 up file whole: EXPECTED COMMIT.
- K1 the check: EXPECTED K03 present true, row_security true, policies 0, rows 0; K04 anon_holds_any false, authenticated_holds_any false; K05 holds_select, holds_insert, holds_update, holds_delete true and holds_truncate, holds_references, holds_trigger false; K06 kind_p 1, kind_c 8, kind_f 0, kind_u 0 and kb_product_keys_pkey, kb_product_keys_keyed, kb_product_keys_prefix_only_keyed, kb_product_keys_prefix_of_key present true; K07 true twice; K08 true; K09 the same value as at K0.
- K1b `SELECT conname FROM pg_constraint WHERE conrelid = 'public.kb_product_keys'::regclass AND contype = 'c' ORDER BY conname;` EXPECTED the three named checks and the five generated column-check names kb_product_keys_key_prefix_check, kb_product_keys_key_version_check, kb_product_keys_outcome_check, kb_product_keys_product_id_check, kb_product_keys_store_key_check (the helper records the names it sees).

## Rows that must be TAKEN

As the superuser, one INSERT each into public.kb_product_keys (product_id, key_version, outcome, store_key, key_prefix); EXPECTED `INSERT 0 1`.

- T01 ('fragrances|testhouse|ember-nine|-', 'k2', 'keyed', 'fragrances|testhouse|ember-nine|-|-', 'fragrances|testhouse|ember-nine')
- T02 ('fragrances|testhouse|ember-nine-twin|-', 'k2', 'keyed', 'fragrances|testhouse|ember-nine|-|-', 'fragrances|testhouse|ember-nine') (a join group: the key is not unique)
- T03 ('fragrances|testhouse|quiet-harbour|-', 'k2', 'no_core', NULL, NULL)
- T04 ('fragrances|testhouse|quiet-harbour|-', 'k10', 'copy_waits', NULL, NULL)
- T05 ('fragrances|testhouse|quiet-harbour-two|-', 'k2', 'too_long', NULL, NULL)

## Rows that must be REFUSED

Each breaks ONE constraint only; EXPECTED the error, its SQLSTATE and the constraint's name. 23505 and 23514 are SOURCED (the 056 local run, on 18.1); 23502 is UNVERIFIED (from memory). Each refused row uses a product id that no TAKEN row holds (most end in "|rNN"), so the primary key is not what refuses it; R01 alone is refused by the primary key.

- R01 T01's row again: kb_product_keys_pkey, 23505.
- R02 ('testhouse|ember-nine|-|-', 'k2', 'no_core', NULL, NULL) (wrong first word): kb_product_keys_product_id_check, 23514.
- R02b ('fragrances|ab', 'k2', 'no_core', NULL, NULL) (13 characters): kb_product_keys_product_id_check, 23514.
- R03 ('fragrances|testhouse|quiet-harbour|r03', 'v2', 'no_core', NULL, NULL): kb_product_keys_key_version_check, 23514.
- R03b ('fragrances|testhouse|quiet-harbour|r03b', 'k1234', 'no_core', NULL, NULL): kb_product_keys_key_version_check, 23514.
- R04 ('fragrances|testhouse|quiet-harbour|r04', 'k2', 'no_size', NULL, NULL): kb_product_keys_outcome_check, 23514.
- R05 ('fragrances|testhouse|ember-nine|r05', 'k2', 'keyed', 'fragrances|testhouse|ember-nine' || '|' || repeat('x', 500), 'fragrances|testhouse|ember-nine') (a key of 532 characters): kb_product_keys_store_key_check, 23514.
- R06 ('fragrances|testhouse|ember-nine|r06', 'k2', 'keyed', 'fragrances|a|-|-', 'fragrances|a') (a prefix of 12 characters): kb_product_keys_key_prefix_check, 23514.
- R07 ('fragrances|testhouse|ember-nine|r07', 'k2', 'keyed', NULL, 'fragrances|testhouse|ember-nine'): kb_product_keys_keyed, 23514.
- R08 ('fragrances|testhouse|quiet-harbour|r08', 'k2', 'no_core', NULL, 'fragrances|testhouse|quiet-harbour'): kb_product_keys_prefix_only_keyed, 23514.
- R09 ('fragrances|testhouse|ember-nine|r09', 'k2', 'keyed', 'fragrances|testhouse|ember-nine|-|-', 'fragrances|testhouse|ember'): kb_product_keys_prefix_of_key, 23514.
- R09b ('fragrances|testhouse|ember-nine|r09b', 'k2', 'keyed', 'fragrances|testhouse|ember-nine-x|-|-', 'fragrances|testhouse|ember-nine'): kb_product_keys_prefix_of_key, 23514.
- R10 ('fragrances|testhouse|quiet-harbour|r10', 'k2', NULL, NULL, NULL): 23502, the column outcome named.

## Roles

- P01 `SET ROLE anon;` `SELECT count(*) FROM public.kb_product_keys;` `RESET ROLE;` EXPECTED 42501 (SOURCED: the 056 local run).
- P02 `SET ROLE authenticated;` an INSERT of a T03-shaped row with the id 'fragrances|testhouse|quiet-harbour|p02'; `RESET ROLE;` EXPECTED 42501.
- P03 `SET ROLE service_role;` `SELECT count(*) FROM public.kb_product_keys;` `RESET ROLE;` EXPECTED 5 (L01 gives service_role BYPASSRLS; a 0 is FAIL).
- P04 `SET ROLE service_role;` `TRUNCATE public.kb_product_keys;` `RESET ROLE;` EXPECTED 42501.

## The trigger

- TR01 read created_at and updated_at of T03; in a new transaction `UPDATE public.kb_product_keys SET outcome = outcome WHERE product_id = 'fragrances|testhouse|quiet-harbour|-' AND key_version = 'k2';` then read again: EXPECTED updated_at later than before, created_at unchanged.

## Again, down, up

- U02 the up file again (rows present): EXPECTED COMMIT; 5 rows; the check as K1 with rows 5.
- O01 `BEGIN;` `DROP FUNCTION public.kb_set_updated_at();` `ROLLBACK;` EXPECTED refused (2BP01, UNVERIFIED (from memory)) AND a DETAIL line names the trigger kb_product_keys_set_updated_at on table kb_product_keys (the wording UNVERIFIED (from memory)); the helper records the DETAIL lines. The refusal alone proves nothing (the 045 and 052 triggers refuse the same DROP without 058): the DETAIL naming kb_product_keys is the proof of the rollback's order note.
- D01 the rollback migrations/rollback/058_ck2b_store_key.sql whole: EXPECTED COMMIT; `SELECT to_regclass('public.kb_product_keys');` NULL; `SELECT to_regprocedure('public.kb_set_updated_at()');` not NULL; the check: K03 present false, K09 the same value as at K0.
- O02 (control, after D01) the statements of O01 again: EXPECTED no DETAIL line names kb_product_keys. With the real 045 and 052 the DROP is still refused by their triggers; with stand-ins and no other trigger it may succeed inside its BEGIN and ROLLBACK; both are PASS.
- D02 the rollback again: EXPECTED COMMIT.
- U03 the up file again: EXPECTED COMMIT; the check as K1 with rows 0.

## Mutants

- M2 (after U03, the table present) `GRANT SELECT ON TABLE public.kb_product_keys TO anon;` then the check: EXPECTED K04 anon_holds_any true; then `REVOKE ALL ON TABLE public.kb_product_keys FROM anon;` and the check again: EXPECTED K04 anon_holds_any false.
- D03 the rollback again: EXPECTED COMMIT; `SELECT to_regclass('public.kb_product_keys');` NULL.
- M1 the up file with its one REVOKE line removed (the default privileges of L01 give anon and authenticated rights on the new table): EXPECTED error "058 assert: an app role holds a privilege on kb_product_keys", the transaction rolled back, and `SELECT to_regclass('public.kb_product_keys');` NULL.

## What was NOT run

- The version guard below 15 (no such server).
- The hosted platform.
- Any row from production.

## Results

The run of the relay's helper on 14 Dec 2026, before the merge: 39 steps ran and passed; 3 were NOT RUN
(stand-ins took the place of the real files, as this page allows). An empty SQLSTATE cell means the helper
reported the step's result only; a PASS on a step that must be refused means its EXPECTED was met.

After this run the up file changed in comment text only: its header and the description of
the table (COMMENT ON TABLE).

| ID | Result | SQLSTATE seen |
|---|---|---|
| L01 | PASS |  |
| G02 | PASS |  |
| L02 | NOT RUN |  |
| L03 | NOT RUN |  |
| G01 | PASS |  |
| L04 | NOT RUN |  |
| K0 | PASS |  |
| U01 | PASS |  |
| K1 | PASS |  |
| K1b | PASS |  |
| T01 | PASS |  |
| T02 | PASS |  |
| T03 | PASS |  |
| T04 | PASS |  |
| T05 | PASS |  |
| R01 | PASS |  |
| R02 | PASS |  |
| R02b | PASS |  |
| R03 | PASS |  |
| R03b | PASS |  |
| R04 | PASS |  |
| R05 | PASS |  |
| R06 | PASS |  |
| R07 | PASS |  |
| R08 | PASS |  |
| R09 | PASS |  |
| R09b | PASS |  |
| R10 | PASS |  |
| P01 | PASS |  |
| P02 | PASS |  |
| P03 | PASS |  |
| P04 | PASS |  |
| TR01 | PASS |  |
| U02 | PASS |  |
| O01 | PASS | 2BP01 |
| D01 | PASS |  |
| O02 | PASS |  |
| D02 | PASS |  |
| U03 | PASS |  |
| M2 | PASS |  |
| D03 | PASS |  |
| M1 | PASS | P0001 |

Server version: PostgreSQL 18.1 (the guard asks for 15 or later); a new database; run at commit bd0e08c82ded of this pull request.
Found, built as stand-in, or NOT RUN (L02 to L04, G01, G02): the three roles existed on the cluster (service_role with BYPASSRLS); L01 set the default privileges (ALL on new tables in schema public for the three roles) and USAGE on the schema; built as stand-ins: public.kb_products and public.kb_product_redirects (each with one text primary key column id) and public.kb_set_updated_at() copied from 045 with its REVOKE and GRANT; L02, L03 and L04 NOT RUN (the stand-ins took their place); G02 ran before the kb_products stand-in existed and G01 before the kb_product_redirects stand-in existed, so both guards met a truly absent object.
Notes: K09 was 0 at K0 (the stand-ins carry no foreign keys); K1 and D01 passed with the same value. O01: the DETAIL named the trigger on kb_product_keys that depends on kb_set_updated_at(). O02: no DETAIL named kb_product_keys; with the stand-ins the DROP succeeded inside its BEGIN and ROLLBACK. M1: the error was the assert's own text and the table was absent after.
