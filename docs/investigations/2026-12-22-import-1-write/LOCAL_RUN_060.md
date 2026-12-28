# Migration 060: the run on a throwaway local PostgreSQL

Every step of this page was run, on the version its Results name; they say so line by line.

Every line below is one step: its ID, who runs it, what it does, then EXPECTED. The operator
runs the steps in this order before the sitting, each with its exact text kept beside the run,
and writes the result of each ID in the Results table. A step is one call of the command-line
client that stops at its first error; every step is its own connection, so nothing of one step
(a SET ROLE, an open transaction) reaches the next, and an open transaction is rolled back when
its connection ends. The steps under "Two connections", and three of the mutants, hold two
connections open side by side.

## What is run, where

- A throwaway PostgreSQL cluster made only for this run from server programs that already stand
  on the machine (nothing is installed), listening on the loopback address only, and removed
  after the run. No address of any server is written here.
- production runs PostgreSQL 17; this run records the version it ran on (the line
  "Server version:" under Results).
- Invented rows only (testhouse, ember-nine, quiet-harbour; hosts under example.test). Nothing
  from production. Every uuid is made by the server's gen_random_uuid(), never typed.
- The real migrations 045, 052, 056 and 059 run first, whole and unedited.
- Made before the first step: cluster_super (the cluster's first role, a superuser), sitting_owner
  (LOGIN, CREATEROLE, no SUPERUSER, no BYPASSRLS) and one database owned by sitting_owner.
- Roles of a step: "sitting" is a connection of sitting_owner, the role that applies the files;
  "superuser" is a connection of cluster_super; "service_role", "anon" and "authenticated" are a
  connection of cluster_super that runs SET ROLE to that role first. Any other role is used
  through SET ROLE written in the step itself.
- A GOOD ELEMENT: all 28 keys, accepted, level_a, A, high, stricter false, written, w3 true, one
  offer (market BH, amount "12.500", BHD, expected_missing, unknown, an address under the shop's
  host in example.test), its id by gen_random_uuid(). With two offers the
  first is a sale and the second a list price of "15.000". It was observed one day ago; "newer"
  means twelve hours ago. Its stamp is one hour before its observed time.
  The capture time of each offer is the observed time.
- THE TIMES: the caller sends every time with Z or a numeric offset, because a time that ends in
  zone letters can read as another moment on PostgreSQL 17 than on 18. No step sends zone letters.
- A pair is one size at one shop. Each step has a pair of its own, unless it names another step's.
- An answer is written as [the words in order], then every count that is not 0. A count that is
  not named is 0. Every answer must hold the eleven counts and the outcomes and no other key.
- The invented schema ember, made in L03a, holds the functions that build the elements and read
  the answers. One of them calls the write function and gives back the SQLSTATE and the line of an
  error; the server has then undone the call, as it does for an error that ends a transaction.
- The lease is held by run-aaaa1111 from S01 on. Each later step that calls renews it first; the
  answer t of that renewal is part of the step and is not repeated below.
- For a step whose error ends the call of the client, the SQLSTATE seen is written beside its ID.

## Setup and guards

- L01 (superuser) the roles anon, authenticated (NOLOGIN) and service_role (NOLOGIN BYPASSRLS); default privileges of sitting_owner in schema public that give all three every right on new tables and on new functions, so that a lost REVOKE shows; `CREATE ROLE ember_writer NOLOGIN NOBYPASSRLS;`; USAGE on schema public for the four: EXPECTED no error
- L02 (sitting) migrations/045_kb_core.sql whole, unedited: EXPECTED COMMIT
- L02a (sitting) migrations/052_kb_brands.sql whole: EXPECTED COMMIT
- L02b (sitting) migrations/056_ck0a_safe_ground.sql whole: EXPECTED COMMIT
- G01 (sitting) the 060 up file whole, before 059: EXPECTED "060 guard: public.kb_offers, public.kb_import_records or public.kb_import_lease is missing (045, then 059 first)", P0001
- G01a (sitting) the functions named import1_write_records: EXPECTED 0
- L03 (sitting) migrations/059_import1_staging.sql whole: EXPECTED COMMIT
- L03a (superuser) the parents (three shops, one product, forty sizes, and one hundred sizes more for W16) and the schema ember with its functions: EXPECTED no error
- G02a (sitting) the constraint kb_offers_observation renamed: EXPECTED no error
- G02 (sitting) the 060 up file whole: EXPECTED "060 guard: the constraint kb_offers_observation is missing", P0001
- G02b (sitting) the constraint's name put back: EXPECTED no error
- G03a (superuser) `ALTER ROLE service_role NOBYPASSRLS;`: EXPECTED no error
- G03 (sitting) the 060 up file whole: EXPECTED "060 guard: service_role does not bypass row security (every call would stop)", P0001
- G03b (superuser) `ALTER ROLE service_role BYPASSRLS;`: EXPECTED no error
- K01 (sitting) the check APPLY_060_CHECK.sql: EXPECTED the BEFORE answers of its header, row for row (C03 count 0, no grantee)
- U01 (sitting) the 060 up file whole: EXPECTED COMMIT
- K02 (sitting) the check: EXPECTED the AFTER answers of its header, row for row (C03 count 1, one grantee)
- K02a (sitting) the server's own value of body_sha256: the sha256 of the function's body as the server keeps it, carriage returns dropped, in base64: EXPECTED /QqwkmJpZaCs8bZWwdQpxlVudN63zPf1r4lPrptRbWM= (the value that the check's header and the sitting page name)
- K03 (sitting) 059's own check APPLY_059_CHECK.sql: EXPECTED it runs whole with no error (the AFTER answers of its header)
- K03a (sitting) one SELECT of 059's facts, as its own page has it: tables with row security, policies, functions, definer functions, constraints, indexes, foreign keys into kb_* tables, and the rights of others on tables, columns and functions: EXPECTED 5, 0, 6, 5, 71, 12, 14, 5, 67, 6 (unmoved by 060)
- G04 (sitting) the 060 up file again: EXPECTED "060 guard: already present: import1_write_records (060 is applied once; read the check file)", P0001

## Rights, lease and shape

- P01 (anon) a call: EXPECTED "permission denied for function import1_write_records", 42501
- P01a (authenticated) a call: EXPECTED "permission denied for function import1_write_records", 42501
- S01 (superuser) as service_role, a good element while no lease was ever taken; while run-bbbb2222 holds it; with p_holder null; and under run-aaaa1111's own lease, moved back in time until it has expired. Then run-aaaa1111 takes the lease; then the staged rows and the offer rows: EXPECTED four times "import1_write_records: the import lease is not held", P0001; the lease is taken (t); 0 staged rows, 0 offer rows
- S02 (service_role) eight calls whose p_rows is null, an object, an empty array, 101 elements, an element that is a text, one without w3, one with a fourth key, one whose offers is an object; then the staged rows and the offer rows: EXPECTED eight times "import1_write_records: p_rows is not an array of 1 to 100 elements of record, offers and w3", P0001; 0 staged rows, 0 offer rows

## Row security

Each step stands inside BEGIN and is rolled back, so no change of a right or a setting stays.

- P02 (superuser) ember_writer, which does not bypass row security, gets service_role's rights on the three tables and EXECUTE, then calls as itself: EXPECTED `query would be affected by row-level security policy for table "kb_import_lease"`, 42501 (the first read of the function stops)
- P03 (superuser) the same with row security disabled on kb_import_lease and kb_import_records: EXPECTED `query would be affected by row-level security policy for table "kb_offers"`, 42501 (the read stops; it does not answer "no row")
- P04 (sitting) `ALTER TABLE public.kb_offers FORCE ROW LEVEL SECURITY;`, then a call as the owning role: EXPECTED `query would be affected by row-level security policy for table "kb_offers"`, 42501
- P05 (superuser) the same FORCE, then a good element as service_role; after the ROLLBACK, the offer rows of the pair and whether row security is still forced (P04 left nothing either): EXPECTED [offer] records 1, offers_inserted 1; 0, f (a role that bypasses is not bound)

## Written

After each call the step reads the staged row (its write state, offers_written, how many ids, whether it has a stamp)
and counts the offer rows of the pair.

- W01 (service_role) a held record, no offers, w3 false: EXPECTED [no_offer] records 1; offers_written, ids and stamp null
- W02 (service_role) a good element; then the staged row; then whether the offer row has the element's id, first_seen and last_seen equal to the stamp, its own captured_at, and the staged row the same id and stamp: EXPECTED [offer] records 1, offers_inserted 1; written, 1, one id, a stamp; t, t, t, t; one offer row
- W03 (service_role) a good element with a sale and a list offer; then whether id a is the sale row's and id b the list row's: EXPECTED [offer] records 1, offers_inserted 2; written, 2, two ids, a stamp; two offer rows; t, t
- W04 (service_role) W02's call again: EXPECTED [known] known 1 (records 0); one offer row of the pair
- W05 (service_role) a newer record of W02's pair; then W02's staged row, the new one, the offer rows, and whether W02's row has a time of withdrawal and the standing offer is the new one's: EXPECTED [offer] records 1, replaced 1, offers_inserted 1, offers_deleted 1; W02's row replaced, its id and stamp kept; one offer row; t, t
- W06 (service_role) a record of that pair observed 18 hours ago: newer than W02's, older than W05's: EXPECTED [pair_newer] records 1, pair_newer 1; its offers_written 0, no id; W05's offer stands (t)
- W07 (service_role) the observed time of W05 with a higher digest, then with a lower one: EXPECTED [offer] records 1, replaced 1, offers_inserted 1, offers_deleted 1; then [pair_newer] records 1, pair_newer 1; one offer row
- W08 (service_role) a pair that holds a house row of another market, 40 days old: EXPECTED [pair_stands] records 1, pair_stands 1; offers_written 0; no offer row added
- W09 (service_role) an own older row whose last_seen a house writer moved by one minute, then a newer record: EXPECTED [pair_stands] records 1, pair_stands 1, replaced 1, offers_left 1; the moved row stands
- W10 (service_role) an own older row whose rung became operator at the same stamp, then a newer record: EXPECTED [pair_stands] records 1, pair_stands 1, replaced 1, offers_left 1; that row stands
- W11 (service_role) an own older staged row whose offer row is gone, then a newer record: EXPECTED [offer] records 1, replaced 1, offers_inserted 1, offers_absent 1; one offer row
- W12 (service_role) a newer record of a pair with an own row, w3 true, no offers: EXPECTED [no_offer] records 1, replaced 1, offers_deleted 1; the pair is empty
- W13 (service_role) a builder_refused, a skipped own_reader and a refused host_closed record in one call, each with w3 false: EXPECTED [no_offer, no_offer, no_offer] records 3
- W14 (service_role) one call of a good element, W02's element, a refused one (an offer with w3 false), a pair with a house row, and a held record: EXPECTED [offer, known, refused, pair_stands, no_offer] records 3, known 1, pair_stands 1, offers_inserted 1; the refused element left no row
- W15 (service_role) the same good element twice in one call: EXPECTED [offer, known] records 1, known 1, offers_inserted 1; one offer row
- W16 (service_role) 100 elements in one call, each a size of its own; then the records, the offers inserted, the number of words and the words that are not offer: EXPECTED 100, 100, 100, 0
- W16a (service_role) the milliseconds that W16's call took, the making of its elements included: EXPECTED no error; the number is kept with the run's private notes (a number of a throwaway cluster says nothing about the store)
- W17 (service_role) whether to_jsonb of a stored offer_stamp is a text that ends in an offset or a Z: EXPECTED t
- W18 (service_role) a record of W12's pair observed 18 hours ago: older than W12's second record, which wrote no offer: EXPECTED [offer] records 1, offers_inserted 1; one offer row (a newer record that wrote no offer does not keep an older one, sent later, from getting one)
- W19 (service_role) two records of one pair in one call, both with w3 true, the older first; then on another pair the newer first: EXPECTED [offer, offer] records 2, replaced 1, offers_inserted 2, offers_deleted 1; one offer row; then [offer, pair_newer] records 2, pair_newer 1, offers_inserted 1; one offer row (offers_inserted counts what went in, not what stands)
- W20 (service_role) a good element whose two offers are the same observation under two ids: EXPECTED [refused_offers] (every count 0); no row; no offer row (two offers must be one sale price below one list price; R01 shows offers_not_inserted)
- W21 (service_role) a record whose observed time is "infinity"; then a good element of the same pair: EXPECTED [refused] (every count 0); then [offer] records 1, offers_inserted 1; no row of the first; one offer row
- W22 (service_role) an offer whose amount is "NaN"; then, on another pair, one whose amount is "12.3456"; then the two amounts as stored: EXPECTED [refused] (every count 0), twice; both empty: neither amount is stored
- W23 (service_role) a good element; then its offer row's last_seen set back to two days ago, before its first_seen, as a late house writer would: EXPECTED an error that names kb_offers_seen_order, 23514

## Refused elements

Each step sends the bad element, or several, then a good one of the same pair.

- F01 (service_role) three offers: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F02 (service_role) an offer of another size: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F03 (service_role) an offer of another shop: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F04 (service_role) an offer with the rung own_token: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F05 (service_role) an offer without offer_id_a: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F06 (service_role) two ids and one offer: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F07 (service_role) two equal ids: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F08 (service_role) a stamp without an offer: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F09 (service_role) an offer with w3 false: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F10 (service_role) w3 true on a held record: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F11 (service_role) a record key missing (run_id): EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F12 (service_role) the record key created_at added: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F13 (service_role) an offer that carries id: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F14 (service_role) an offer without in_stock: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F15 (service_role) an offer whose amount is null: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F16 (service_role) a record observed two days ahead: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F17 (service_role) an offer stamp two hours ahead, its record observed three hours ahead: EXPECTED [refused, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F18 (service_role) an offer stamp one microsecond after the record's observed time; the good element's stamp is that time itself: EXPECTED [refused_stamp, offer] records 1, offers_inserted 1; no row of the bad one; one offer row
- F19 (service_role) an offer whose capture time is one second after the record's observed time, a day before it, "infinity", and null, each in an element of its own; then a good element, whose capture time is the observed time: EXPECTED [refused_capture, refused_capture, refused_capture, refused_capture, offer] records 1, offers_inserted 1; no row of a bad one; one offer row
- F20 (service_role) two offers that are two list prices, two sale prices, a sale price equal to its list price, a sale price above its list price, two markets, and two currencies, each in an element of its own; then one sale price below one list price, and on another pair the same with the list price first: EXPECTED [refused_offers, refused_offers, refused_offers, refused_offers, refused_offers, refused_offers, offer, offer] records 2, offers_inserted 4; no row of a bad one; two offer rows on each pair

## Calls that stop whole

Each step first writes an own row on a pair. Then one call sends a good element of another pair, a newer record of the
own row's pair, and the bad element. The step reads the SQLSTATE, the three staged rows of the call, the own row, and the offer
rows of the three pairs.

- E01 (service_role) observed_at "yesterday-ish": EXPECTED 22007; no row of the call; the own row still written, its offer still there
- E02 (service_role) line_no 0: EXPECTED 23514; no row of the call; the own row still written, its offer still there
- E03 (service_role) a size with no parent row: EXPECTED 23503; no row of the call; the own row still written, its offer still there
- E04 (service_role) an offer id that stands in kb_offers already (W03's): EXPECTED 23505; no row of the call; the own row still written, its offer still there
- E05 (service_role) an offer whose market is null: EXPECTED 23502; no row of the call; the own row still written, its offer still there

## Two connections

"First" holds its transaction open until "second" is seen waiting on a lock, then commits. Where a step does otherwise,
it says so.

- R01 (first: superuser; second: service_role) first: a house row on the key of the element's second offer; second: that element of two offers: EXPECTED after the commit [pair_raced] records 1, pair_raced 1, offers_not_inserted 1; only the house row; offers_written 0, no id
- R02 (first: superuser; second: service_role) first: a staged held row of the same digest; second: the good element: EXPECTED after the commit [known] known 1 (records 0); the row of first stands; no offer row of the pair
- R03 (first: service_role; second: sitting) first: a call, its transaction held open; second: 059's rollback, which waits five seconds; then first commits and second runs that rollback again: EXPECTED "canceling statement due to lock timeout", 55P03, nothing dropped (5 tables, 6 functions); after the commit the rollback refuses with "imported offer row(s) stand", P0001, nothing dropped
- R04 (first: sitting; second: service_role) first: `LOCK TABLE public.kb_import_records IN SHARE MODE;`, held until second has answered; second: `SET lock_timeout = '2s';` and a good element: EXPECTED "canceling statement due to lock timeout", 55P03; no staged row, no offer row
- R05 (first: superuser; second: service_role) first: the lease row's holder made run-bbbb2222, then R04's LOCK TABLE, in one transaction; second: a good element (its first lease test still reads the old holder; the call waits at its first write). At the end the superuser puts run-aaaa1111 back: EXPECTED after the commit "import1_write_records: the import lease is not held", P0001; no staged row and no offer row of the call
- R06 (first: superuser; second: service_role) the holder stays. First sets the lease's end three seconds ahead, then holds R04's LOCK TABLE as the owning role; second: a good element, sent at once; first commits five seconds later. At the end run-aaaa1111 takes the lease again: EXPECTED "import1_write_records: the import lease is not held", P0001; no row of the call; the lease is taken (t)
- R07 (first: service_role; second: service_role) two calls on one pair at once. First: a call, its transaction held open; second: a call with a newer record of the pair at another amount, which waits for the first call; then first commits: EXPECTED [offer] records 1, offers_inserted 1; after the commit second answers [offer] records 1, replaced 1, offers_inserted 1, offers_deleted 1; the first staged row replaced, the second written; one offer row
- R08 (first: service_role; second: service_role) the same call twice at once; first commits: EXPECTED after the commit second answers [known] known 1; one offer row, one staged row
- R09 (first: service_role; second: service_role) the same call twice at once; first ends with ROLLBACK: EXPECTED after the ROLLBACK second answers [offer] records 1, offers_inserted 1; one offer row, one staged row
- R10 (first: superuser; second: service_role) second writes an own row. First: that offer row's last_seen moved by one minute, held open; second: a newer record of the pair, which waits at the delete: EXPECTED after the commit [pair_stands] records 1, pair_stands 1, replaced 1, offers_left 1; the moved row stands
- R11 (first: superuser; second: service_role) second writes an own row. First: that staged row made withdrawn and its offer row deleted, held open; second: a newer record of the pair, which waits at the replace: EXPECTED after the commit [offer] records 1, offers_inserted 1 (replaced 0); the first staged row still reads withdrawn; one offer row
- R12 (first: sitting; second: service_role) R04 with `SET statement_timeout = '2s';` in place of the lock timeout: EXPECTED "canceling statement due to statement timeout", 57014; no staged row, no offer row
- R13 (first: superuser; second: service_role) second: `BEGIN ISOLATION LEVEL REPEATABLE READ;` and a read of the pair, which is empty; first: a house row of another market on that pair, committed at once; second: a good element of the pair, then ROLLBACK: EXPECTED 0; then "import1_write_records: the call needs read committed", P0001; no staged row; only the house row (at that level a call would not see the house row, so it is stopped)
- R14 (first: sitting; second: service_role) first: R04's LOCK TABLE; second: a good element, which waits; first, two seconds later: `DROP TABLE public.kb_import_lease;`, so that each waits for the other (what 059's rollback could meet): EXPECTED first stops with "deadlock detected", 40P01; second then answers [offer] records 1, offers_inserted 1; the lease table stands (t)

## Plans

- X00 (superuser) 60,000 invented written rows (20 shops, 1,000 sizes, 3 records a pair), one offer row for each of the 20,000 pairs with the id and the stamp of the pair's newest record, the parents of all, ANALYZE of both tables; then the rows of these shops: EXPECTED 60000, 20000
- X01 (superuser) EXPLAIN of the import's pair read: `SELECT record_sha256, variant_id, offer_id_a, offer_id_b, offer_stamp, observed_at, write_state, merchant_id FROM public.kb_import_records WHERE merchant_id = <one> AND variant_id = ANY (<68 sizes>) AND offers_written > 0 ORDER BY record_sha256 LIMIT 500`, and the same with `record_sha256 > <k>`; whether each plan names idx_kb_import_records_written: EXPECTED t, t. If not, no index is added here: whether the read needs one is asked again
- X02 (superuser) EXPLAIN of the function's test for a newer row of the pair, of its replace update and of its read of the pair's offer rows; whether the first two name idx_kb_import_records_written and the third an index of kb_offers: EXPECTED t, t, t

## Down and up

- D00 (superuser) the row counts of kb_import_records and kb_offers are kept in the schema ember: EXPECTED no error
- D01 (sitting) the rollback migrations/rollback/060_import1_write_records.sql: EXPECTED COMMIT
- D01a (sitting) the check: EXPECTED the BEFORE answers of its header, row for row (C03 count 0, no grantee)
- D01b (superuser) whether the counts of kb_import_records and kb_offers equal those of D00, and are above 0: EXPECTED t, t, t
- D02 (sitting) the rollback again: EXPECTED COMMIT (nothing to drop)
- D03 (sitting) the 060 up file again: EXPECTED COMMIT
- D03a (sitting) W04's call: EXPECTED [known] known 1
- D04 (sitting) THE WRONG ORDER begins: the import's offer rows deleted by id and stamp (those of the plans too); then how many still stand: EXPECTED 0
- D04a (sitting) 059's rollback with 060 still standing: EXPECTED COMMIT (059's rollback does not know 060)
- D04b (sitting) the functions named import1_write_records: EXPECTED 1 (left standing without its tables)
- D04c (sitting) a call: EXPECTED an error whose line ends in "does not exist", 42704 or 42P01 (the one seen is written beside the ID)
- D04d (sitting) the 060 rollback: EXPECTED COMMIT
- K04 (sitting) the check with 059 and 060 both gone: EXPECTED no error; C02 false for kb_import_records and kb_import_lease; C03 count 0; C05 insert_columns 0, update_columns 0, records_select false, lease_select false; C06 count 0; the other lines as BEFORE
- H01 (sitting) migrations/059_import1_staging.sql again: EXPECTED COMMIT
- H01a (sitting) A HALF APPLY: the 060 up file cut before its last line `COMMIT;`, run, the connection ends: EXPECTED no error
- H01b (sitting) the functions named import1_write_records: EXPECTED 0 (nothing of the half apply stands)

## Mutants

Each mutant is a copy of the 060 up file with ONE exact change, run whole in place of 060 after the 060 rollback, in the same
step. M01 to M06 are refused by the file's own assert and leave no function. M07 to M13 are applied, and an earlier step, run
again on a new pair, gives another answer.

- M01 (sitting) the REVOKE line removed: EXPECTED "060 assert: a role other than the owner and service_role holds EXECUTE: <names>", P0001
- M01a (sitting) the functions named import1_write_records: EXPECTED 0
- M02 (sitting) SECURITY DEFINER: EXPECTED "060 assert: the security, volatility, settings, grant or body of import1_write_records differs", P0001
- M02a (sitting) the functions named import1_write_records: EXPECTED 0
- M03 (sitting) the line that turns row security off removed: EXPECTED "060 assert: the security, volatility, settings, grant or body of import1_write_records differs", P0001
- M03a (sitting) the functions named import1_write_records: EXPECTED 0
- M04 (sitting) a grant to authenticated added: EXPECTED "060 assert: a role other than the owner and service_role holds EXECUTE: authenticated", P0001
- M04a (sitting) the functions named import1_write_records: EXPECTED 0
- M05 (sitting) the grant to service_role removed: EXPECTED "060 assert: the security, volatility, settings, grant or body of import1_write_records differs", P0001
- M05a (sitting) the functions named import1_write_records: EXPECTED 0
- M06 (sitting) `PERFORM 'execute';` added in the body: EXPECTED "060 assert: the security, volatility, settings, grant or body of import1_write_records differs", P0001
- M06a (sitting) the functions named import1_write_records: EXPECTED 0
- M06b (service_role) run-aaaa1111 takes the lease (the tables are new since H01): EXPECTED t
- M07 (sitting) the look for another writer's row after the offer inserts made false: EXPECTED COMMIT
- M07a (first: superuser; second: service_role) R01 on a new pair: EXPECTED [offer] records 1, offers_inserted 1, offers_not_inserted 1 (R01 gives pair_raced); both offer rows stand
- M07b (sitting) the check while the body of M07 stands: EXPECTED the AFTER answers of its header but one: body_sha256 reads another value, so the check sees that another body stands
- M08 (sitting) the stamp test of the delete removed: EXPECTED COMMIT
- M08a (service_role) W09 on a new pair: EXPECTED [offer] records 1, replaced 1, offers_inserted 1, offers_deleted 1 (W09 gives offers_left 1): the moved row is lost
- M09 (sitting) the rung test of the delete removed: EXPECTED COMMIT
- M09a (service_role) W10 on a new pair: EXPECTED [offer] records 1, replaced 1, offers_inserted 1, offers_deleted 1 (W10 gives offers_left 1): the operator's row is lost
- M10 (sitting) the raise after a staged row that was not inserted removed: EXPECTED COMMIT
- M10a (first: superuser; second: service_role) R02 on a new pair: EXPECTED [offer] records 1, offers_inserted 1 (R02 gives known): an offer row stands that no staged row names
- M11 (sitting) offers_written set to the number of offers sent: EXPECTED COMMIT
- M11a (service_role) W08 on a new pair: EXPECTED 23514 (W08 gives pair_stands); no staged row
- M12 (sitting) `WHEN OTHERS THEN v_word := 'refused';` added: EXPECTED COMMIT
- M12a (service_role) E02 on new pairs: EXPECTED [offer, offer, refused] records 2, replaced 1, offers_inserted 2, offers_deleted 1 (E02 stops the whole call)
- M13 (sitting) the second lease test removed: EXPECTED COMMIT
- M13a (first: superuser; second: service_role) R05 on a new pair: EXPECTED [offer] records 1, offers_inserted 1 (R05 stops the call): written for a run that had lost its lease
- M14 (sitting) the 060 rollback after the mutants: EXPECTED COMMIT
- M14a (sitting) the true 060 up file: EXPECTED COMMIT
- M14b (sitting) the check: EXPECTED the AFTER answers of its header, row for row (C03 count 1, one grantee)

## What was NOT run

- The version guard below 15 (no such server).
- The hosted platform and its SQL editor.
- Any row from production.
- PostgreSQL 17, when the run's own version differs: the version is the one the Results name.
- The moment between the second lease test and the commit: a lease that is taken in that moment is
  not seen, and no step can hold a call there.
- An offer row of another writer that commits after the function's last look at the offers.
- The time of a call on the store: W16a takes a time on a throwaway cluster, which says nothing
  about the store, so this page gives no number.

## Results

Run on 23 Dec 2026, on a throwaway local cluster: invented rows, the loopback address only, removed
after the run. Every step came out as this page expects: 142 of 142. PASS for a step that came out
as the page expects, and the SQLSTATE seen for a step whose error ended the client's call. A PASS
on a step that must be refused means the refusal was seen.

What this run does not show: it ran on PostgreSQL 18.1 in a cluster without a locale, while the
database this text is written for runs 17.6 with the ICU provider and an English UTF-8 collation.
Not called on 17 before the first import write; replacing an older offer is first met on 17 later.

After this run only comment lines changed in the up file and in the check: their head notes.

Server version: PostgreSQL 18.1 (production runs PostgreSQL 17)

| ID | Result | SQLSTATE seen |
|---|---|---|
| L01 | PASS |  |
| L02 | PASS |  |
| L02a | PASS |  |
| L02b | PASS |  |
| G01 | PASS | P0001 |
| G01a | PASS |  |
| L03 | PASS |  |
| L03a | PASS |  |
| G02a | PASS |  |
| G02 | PASS | P0001 |
| G02b | PASS |  |
| G03a | PASS |  |
| G03 | PASS | P0001 |
| G03b | PASS |  |
| K01 | PASS |  |
| U01 | PASS |  |
| K02 | PASS |  |
| K02a | PASS |  |
| K03 | PASS |  |
| K03a | PASS |  |
| G04 | PASS | P0001 |
| P01 | PASS | 42501 |
| P01a | PASS | 42501 |
| S01 | PASS |  |
| S02 | PASS |  |
| P02 | PASS | 42501 |
| P03 | PASS | 42501 |
| P04 | PASS | 42501 |
| P05 | PASS |  |
| W01 | PASS |  |
| W02 | PASS |  |
| W03 | PASS |  |
| W04 | PASS |  |
| W05 | PASS |  |
| W06 | PASS |  |
| W07 | PASS |  |
| W08 | PASS |  |
| W09 | PASS |  |
| W10 | PASS |  |
| W11 | PASS |  |
| W12 | PASS |  |
| W13 | PASS |  |
| W14 | PASS |  |
| W15 | PASS |  |
| W16 | PASS |  |
| W16a | PASS |  |
| W17 | PASS |  |
| W18 | PASS |  |
| W19 | PASS |  |
| W20 | PASS |  |
| W21 | PASS |  |
| W22 | PASS |  |
| W23 | PASS | 23514 |
| F01 | PASS |  |
| F02 | PASS |  |
| F03 | PASS |  |
| F04 | PASS |  |
| F05 | PASS |  |
| F06 | PASS |  |
| F07 | PASS |  |
| F08 | PASS |  |
| F09 | PASS |  |
| F10 | PASS |  |
| F11 | PASS |  |
| F12 | PASS |  |
| F13 | PASS |  |
| F14 | PASS |  |
| F15 | PASS |  |
| F16 | PASS |  |
| F17 | PASS |  |
| F18 | PASS |  |
| F19 | PASS |  |
| F20 | PASS |  |
| E01 | PASS |  |
| E02 | PASS |  |
| E03 | PASS |  |
| E04 | PASS |  |
| E05 | PASS |  |
| R01 | PASS |  |
| R02 | PASS |  |
| R03 | PASS | 55P03 P0001 |
| R04 | PASS | 55P03 |
| R05 | PASS | P0001 |
| R06 | PASS | P0001 |
| R07 | PASS |  |
| R08 | PASS |  |
| R09 | PASS |  |
| R10 | PASS |  |
| R11 | PASS |  |
| R12 | PASS | 57014 |
| R13 | PASS | P0001 |
| R14 | PASS | 40P01 |
| X00 | PASS |  |
| X01 | PASS |  |
| X02 | PASS |  |
| D00 | PASS |  |
| D01 | PASS |  |
| D01a | PASS |  |
| D01b | PASS |  |
| D02 | PASS |  |
| D03 | PASS |  |
| D03a | PASS |  |
| D04 | PASS |  |
| D04a | PASS |  |
| D04b | PASS |  |
| D04c | PASS | 42704 |
| D04d | PASS |  |
| K04 | PASS |  |
| H01 | PASS |  |
| H01a | PASS |  |
| H01b | PASS |  |
| M01 | PASS | P0001 |
| M01a | PASS |  |
| M02 | PASS | P0001 |
| M02a | PASS |  |
| M03 | PASS | P0001 |
| M03a | PASS |  |
| M04 | PASS | P0001 |
| M04a | PASS |  |
| M05 | PASS | P0001 |
| M05a | PASS |  |
| M06 | PASS | P0001 |
| M06a | PASS |  |
| M06b | PASS |  |
| M07 | PASS |  |
| M07a | PASS |  |
| M07b | PASS |  |
| M08 | PASS |  |
| M08a | PASS |  |
| M09 | PASS |  |
| M09a | PASS |  |
| M10 | PASS |  |
| M10a | PASS |  |
| M11 | PASS |  |
| M11a | PASS |  |
| M12 | PASS |  |
| M12a | PASS |  |
| M13 | PASS |  |
| M13a | PASS |  |
| M14 | PASS |  |
| M14a | PASS |  |
| M14b | PASS |  |
