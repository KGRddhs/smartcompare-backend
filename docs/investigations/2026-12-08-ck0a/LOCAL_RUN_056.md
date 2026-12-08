# Migration 056 (CK0a safe ground): the record of a real local run

This page is public. Every row named here was invented for the run on a
throwaway server and deleted with it; nothing here comes from the production
database. The run was asked for by the relay's ruling of 8 Dec (point 2),
after the check file failed on the production server before it printed a row.

Marks: UNVERIFIED (from memory) means product knowledge that this run and the
repository do not confirm.

## What was run, where

- Date: 8 Dec 2026 (UTC evening). One program ran every step below in order
  and logged each statement, its exit code and the server's answer.
- Server: PostgreSQL 18.1 (server_version_num 180001), the programs installed
  on the author's computer, on a throwaway cluster made for this run only:
  initdb with encoding UTF8 and locale C, one pg_hba rule (trust for
  127.0.0.1 only), listening on 127.0.0.1 on a port of its own (never the
  default port), stopped and its folder deleted at the end. The installed
  service and its data were not touched.
- Production runs PostgreSQL 17.6. So this run cannot prove behaviour that
  differs between 17 and 18 (see the last section).
- Every statement went through psql as the cluster's superuser, with
  ON_ERROR_STOP; the role tests switched role with SET ROLE.
- The files run: migrations/056_ck0a_safe_ground.sql,
  migrations/rollback/056_ck0a_safe_ground.sql and
  docs/investigations/2026-12-08-ck0a/APPLY_056_CHECK.sql as they stand in
  this commit (the check with the round 2 fix), and the check file as first
  committed, to see the fault.

## How the tables were made

1. Three roles first, as the hosted product has them: anon and authenticated
   (NOLOGIN), service_role (NOLOGIN, BYPASSRLS). That the hosted product's
   service_role has BYPASSRLS is UNVERIFIED (from memory); the relay can
   confirm it by one read of pg_roles (rolbypassrls of service_role).
   Then, as the hosted product is believed to set them (UNVERIFIED (from
   memory); the relay can confirm it by one read of pg_default_acl): USAGE on
   schema public for the three roles, and default privileges so that every
   table the admin creates in public gives ALL to anon, authenticated and
   service_role. 045 and 052 then ran with those default privileges in
   force, so the app roles held privileges unless a file revoked them.
2. migrations/045_kb_core.sql, the whole file, unedited, read from main
   through git (its LF sha256 equals the value pinned by the repository's
   tests). NO statement of 045 was left out: the bare server has
   gen_random_uuid, and 045 needs no extension and no schema other than
   public.
3. migrations/052_kb_brands.sql, the whole file, unedited (kb_brands has no
   foreign key, but it is a kb_* table the check counts on production).
4. No other migration was run. No later migration changes a kb_* foreign key
   (048 touches kb_feedback only through a delete in the account hook, a
   function on user tables this run did not make).
5. A catalog read then showed exactly the eight foreign keys the up file's
   guard names, each with its child, column and parent, delete rule c,
   update rule a, not deferrable and validated.

## The steps and their results

| Step | Statement class | Result |
|---|---|---|
| Check as first committed | one read-only statement | refused: 42725, operator is not unique: unknown \|\| "char" (fault 1 reproduced on 18.1, as the relay saw on 17.6) |
| Check BEFORE (fixed) | one read-only statement | K01 the eight keys, all delete_rule=c update_rule=a deferrable=false validated=true; K02, K03 and K06 no row; K07 the local server_version_num |
| Guard 1: kb_reviews renamed away, then the up file (unedited) | one transaction | refused: P0001, 056 guard: missing relation(s): public.kb_reviews; the check grid unchanged by it; renamed back, the grid equal to BEFORE |
| Guard 2: kb_specs_product_id_fkey re-made DEFERRABLE, then the up file | one transaction | refused: P0001, 056 guard: foreign key(s) not as 045 left them: kb_specs_product_id_fkey; grid unchanged; key re-made as 045 makes it, grid equal to BEFORE |
| Guard 3: an empty public.kb_before_values made by hand (half state), then the up file | one transaction | refused: P0001, 056 guard: a CK0a table exists while a 045 key is still a cascade (half state); grid unchanged; table dropped, grid equal to BEFORE |
| Guard 4: a scratch table with a foreign key into kb_products, then the up file | one transaction | refused: P0001, 056 guard: a foreign key into a kb_* table that this file does not know; grid unchanged; table dropped, grid equal to BEFORE |
| M1: a copy of the up file without its three REVOKE statements (made by the run program, outside the repository) | one transaction | refused by the file's own assert: P0001, 056 assert: an app role holds a privilege on a CK0a table; the check grid equal to BEFORE |
| M2: a copy without the three REVOKE statements and without the assert's app-role block | one transaction | committed; K03 then showed anon=true authenticated=true on all three tables; as anon and as authenticated (SET ROLE) SELECT, UPDATE and DELETE on each of the three tables were NOT refused (with row security on and no policy such a statement runs without an error and touches no row, so only the privilege refuses it; INSERT and TRUNCATE were not tried in M2); the rollback file then put BEFORE back, grid equal |
| Up file | one transaction: guard, 24 key swaps, 3 tables, RLS, grants, assert | success |
| Check AFTER | read-only | K01 14 keys, all delete_rule=r update_rule=a deferrable=false validated=true; K02 three tables row_security=true policies=0; K03 anon=false authenticated=false on all three, service_role_held INSERT,SELECT on kb_merge_log and kb_before_values and DELETE,INSERT,SELECT,UPDATE on kb_product_redirects; K04 0 for the three new tables; K06 0 |
| Up file a second time | same | success; the check grid equal to the AFTER grid, value for value |
| Invented rows | insert as the superuser | one merchant, ten products, two variants, one offer, two images, one spec, one review, one feedback row |
| Delete a product with a variant | delete | refused: 23001, violates RESTRICT setting of foreign key constraint kb_variants_product_id_fkey |
| Delete a variant with an offer | delete | refused: 23001, kb_offers_variant_id_fkey |
| Delete a merchant with an offer | delete | refused: 23001, kb_offers_merchant_id_fkey |
| Delete a product with an image, a spec, a review, a feedback row (one product each) | delete | refused: 23001, kb_images_product_id_fkey, kb_specs_product_id_fkey, kb_reviews_product_id_fkey, kb_feedback_product_id_fkey |
| Delete a variant with an image | delete | refused: 23001, kb_images_variant_id_fkey |
| Control: delete a product with nothing under it | delete | success |
| anon, then authenticated (SET ROLE): SELECT, INSERT, UPDATE, DELETE, TRUNCATE on each of the three new tables | 30 statements | all refused: 42501, permission denied for table (the table named) |
| service_role on kb_merge_log | INSERT, SELECT; UPDATE, DELETE, TRUNCATE | INSERT and SELECT work; the other three refused: 42501 |
| service_role on kb_product_redirects | INSERT, SELECT, UPDATE, DELETE; TRUNCATE | the four work; TRUNCATE refused: 42501 |
| service_role on kb_before_values | INSERT, SELECT; UPDATE, DELETE, TRUNCATE | INSERT and SELECT work; the other three refused: 42501 |
| service_role REFERENCES and TRIGGER on the three | catalog read (has_table_privilege) | neither held on any |
| An undo of the merge, logged by service_role | insert | success |
| A second undo of the same merge | insert | refused: 23505, kb_merge_log_undo_once |
| A redirect to itself | insert | refused: 23514, kb_product_redirects_not_self |
| kb_feedback as a table name in kb_before_values | insert | refused: 23514, kb_before_values_table_name_check |
| A merge-log row with an unknown kind | insert | refused: 23514, kb_merge_log_kind_check |
| A merge of a product with itself | insert | refused: 23514, kb_merge_log_two_products |
| An undo that names no merge | insert | refused: 23514, kb_merge_log_undo_names_merge |
| A redirect whose pair is not its merge row's pair | insert | refused: 23503, kb_product_redirects_merge_fkey |
| A redirect whose target is itself redirected (with its own merge row) | insert | accepted: nothing in the files refuses it (one hop is a writer rule); the check's K06 showed 1 |
| Delete a product that a merge row and a redirect name | delete | refused: 23001, kb_merge_log_winner_fkey |
| Rollback while the new tables hold rows | one transaction | refused: P0001, 056 rollback refused: kb_product_redirects holds rows; the check grid afterwards equal to the grid before, value for value |
| Empty the three new tables, then the rollback | delete as the superuser; one transaction | success; the check shows K01, K02, K03, K06 and K07 exactly as BEFORE; K04 and K05 of the old tables unchanged |
| Up file again, then the rollback again | two transactions | both succeed; the check after each equals AFTER and BEFORE in K01, K02, K03, K06 and K07 |
| After the rollback: delete the product with an image | delete | success, and its image went with it (the cascade is back) |
| Stop the server, check it is down, delete the folder | server control | done |

The program's own count: 183 logged steps, every expectation met, in the
clean run. Because the app roles held the default privileges, the 30
refusals, service_role's exact grants and K03 anon=false
authenticated=false after the real up file are the work of its REVOKE and
GRANT lines: M2 shows SELECT, UPDATE and DELETE going through without them.
The version guard (PostgreSQL 15 or later) cannot be provoked on 18.1.

## Faults the run found

- Fault 1 of the relay's ruling, reproduced: the check as first committed
  stops with 42725 on 18.1 too. The fix in this commit casts the two K01
  operands (con.confdeltype::text and con.confupdtype::text); the fixed
  check ran clean at every step. A static test row now fails if any "char"
  catalog column stands next to || without its own ::text cast.
- No fault in the up file or the rollback: neither was changed.
- One fault of the run program itself, not of the files: its first run
  expected 23503 for the refused deletes. On 18.1 ON DELETE RESTRICT
  answers 23001 (restrict_violation), with the message "violates RESTRICT
  setting of foreign key constraint" and the constraint's name. On 17 it is
  expected to answer 23503 (foreign_key_violation) with the older message
  "violates foreign key constraint": UNVERIFIED (from memory); an 18.1 run
  cannot show the 17 answer. The expectation was set to the 18.1 answer and
  the whole run was done again from a fresh cluster. A later program run
  added the default privileges, the guard's refusals and the two mutants;
  the record above is that last, clean run.

## What was NOT run

- Nothing on the production database: not the check, not the up file, not
  the rollback. The sitting and the snapshot were not run.
- The guard's version refusal (it needs PostgreSQL 15 or later) cannot be
  provoked on 18.1; its other four refusals were provoked (above).
- The hosted product's editor role (the run used a superuser) and its own
  copies of the three roles were not reproduced; the default privileges
  were set as believed, not read from production.
- Lock waits against live readers and writers were not measured.

## What an 18.1 run cannot prove about a 17.6 server (UNVERIFIED (from memory))

- In 18 a NOT NULL constraint is a row of pg_constraint (contype n); in 17 it
  is not. Every read of pg_constraint in the three files filters by
  contype = 'f', so both versions see the same rows.
- 18 adds foreign keys that are NOT ENFORCED (a conenforced column) and
  temporal keys; 17 has neither. The files read neither column and create
  only plain enforced keys.
- The resolution of a text literal joined to a "char" value changed in 15,
  so 17 and 18 both refuse the old K01 form; the relay saw it on 17.6 and
  this run on 18.1. Joins of text to name (relname, conname) resolve to text
  in both.
- The refused parent delete: on 18.1 it answers 23001 (restrict_violation,
  "violates RESTRICT setting of foreign key constraint"); on 17 it is
  expected to answer 23503 (foreign_key_violation, "violates foreign key
  constraint"). An 18.1 run cannot show the 17 answer. The refusal itself
  and the constraint it names are the same; nothing in the three files or
  in the sitting depends on the code.
- The other codes and messages seen here (23503 for an insert that breaks a
  foreign key, 23505, 23514, 42501, P0001) are long-standing and expected to
  be the same in 17.
- The local cluster sorts in the C collation; production sorts in its own
  collation. K05 and the snapshot's line order are only comparable on the
  same server, which is why the snapshot lines are sorted by the database
  they come from.
- MAINTAIN is a table privilege from 17 on. K03 and the up file's assert
  test the seven older privileges only (naming MAINTAIN would break 15 and
  16); REVOKE ALL removes MAINTAIN too, so today's files leave the app roles
  without it, but the check does not show it.
