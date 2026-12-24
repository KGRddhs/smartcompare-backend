# Migration 062: the run on a local PostgreSQL

Made on 24 Dec 2026, before the merge, by a script that ran the files of this change as
they stand: the up file, the rollback and the check. Not a line of them was edited for
the run, except where a step says so.

## What was run, where

- A throwaway PostgreSQL 18.1 made for the run and removed after it. It listened on the
  machine's own loopback only.
- Invented rows only ("testhouse", "ember-nine" and a shop under the test domain);
  nothing from production.
- The files ran as an owner that is no superuser. The rows were written as service_role,
  as the jobs write them.
- Every call stops at its first error.
- "The schema" is: columns in their order, constraints, indexes, triggers, policies, rights
  on tables, columns and functions, and the text of the functions.

## The files that ran

The sha256 of each file, in base64, with LF line ends:

| File | sha256 |
|---|---|
| 062_kb_offers_shop_title.sql | 868e1oDGlPzSgYpXM5KktkeJx/nxQ2/Du64eNJozmA0= |
| rollback/062_kb_offers_shop_title.sql | a3D8zM7lZ+F2p1YmsUBJrNG/arhVR+MiAFVWvJBIiGk= |
| APPLY_062_CHECK.sql | PFaBO4pxyi9ZfBfUysONPkr5boXGxXWyzkepnF0MrsU= |

## Steps and results

95 checks in 30 steps, all PASS.

| Step | Checks | What | Expected | SQLSTATE | Result |
|---|---|---|---|---|---|
| L01 | 5 | The roles anon, authenticated, service_role and an owner that is no superuser; two databases; default rights on new tables for the three app roles, so that a lost REVOKE would show; empty stand-ins for the one table and the two functions that 057 reads | no error |  | PASS |
| G01 | 1 | 062 on a database without 045 | refused: 062 guard: public.kb_offers is missing (045 first) | P0001 | PASS |
| L02 | 7 | 045, 052 and 056 to 060, whole, as they stand in the repository | no error |  | PASS |
| L03 | 1 | One invented shop, product and size, and two prices, written as service_role | no error |  | PASS |
| K01 | 1 | The check | all 23 answers as BEFORE in its header, rows 2 |  | PASS |
| K07 | 1 | The check as a role that may read every table but not past its row level security | no error and rows 0: the answer that its header calls a STOP |  | PASS |
| O01 | 4 | The second database: 045 only, the check, 062, the check | BEFORE, then AFTER, rows 0 |  | PASS |
| O05 | 7 | There: 052 and 056 to 060 on top of 062, the check | no error; AFTER |  | PASS |
| M01 | 3 | 062 with a column of another type; with a default; not empty and with a default | refused: 062 assert: the three columns are not there as empty text columns | P0001 | PASS |
| M04 | 2 | 062 without one of its checks | refused: 062 assert: a length check is missing; the schema as before | P0001 | PASS |
| G02 | 3 | 062 while another connection reads the table for nine seconds | refused after five seconds: canceling statement due to lock timeout; the schema as before | 55P03 | PASS |
| G03 | 5 | A column shop_title of another type stands there already; the check | refused by the assert; the check says other; the schema as before | P0001 | PASS |
| G04 | 4 | A column shop_brand of the right type but without its check stands there already | refused: 062 assert: a length check is missing | P0001 | PASS |
| G05 | 8 | anon may read the table; authenticated may change it | refused twice: 062 assert: an app role holds a privilege on a new column | P0001 | PASS |
| U01 | 4 | 062 whole; the check; the old 14 fields of every row; what is new in the schema | no error; AFTER; the fields equal; three columns and three checks, nothing else (their comments were not compared) |  | PASS |
| O07 | 1 | The schema of the two databases | the same: 062 before 052 to 060 or after them |  | PASS |
| U02 | 3 | 062 again | no error; nothing changes |  | PASS |
| W01 | 4 | As service_role: prices with texts of 1 character, of 512, 256 and 128 Arabic letters, and with none | taken |  | PASS |
| R01 | 2 | An empty title; one of 513 characters | refused by kb_offers_shop_title_len | 23514 | PASS |
| R03 | 2 | An empty option text; one of 257 characters | refused by kb_offers_shop_option_len | 23514 | PASS |
| R05 | 2 | An empty brand text; one of 129 characters | refused by kb_offers_shop_brand_len | 23514 | PASS |
| W05 | 2 | As service_role: the change of a stored price that has all three texts: a new title, the option text emptied | taken |  | PASS |
| P01 | 4 | anon and authenticated read, change or write one of the columns | refused | 42501 | PASS |
| P05 | 1 | anon calls kb_product_card | refused | 42501 | PASS |
| C01 | 5 | kb_product_card and kb_offers_latest as service_role; the check | the card's prices hold the three names, the view does not; AFTER with the rows written |  | PASS |
| B01 | 3 | The rollback; the check | no error; the schema from before 062; BEFORE with the rows written |  | PASS |
| B02 | 2 | The rollback again | no error; nothing changes |  | PASS |
| B03 | 2 | The rollback on the second database | no error; the schema from before 062 |  | PASS |
| U03 | 3 | 062 once more; the check | no error; the same schema as after U01; AFTER |  | PASS |
| T01 | 3 | 062 on 50,000 invented prices | no error, well under one second |  | PASS |

## What was NOT run

- The version guard below 15 (no such server).
- The hosted platform and its web interface.
- Any row from production.
