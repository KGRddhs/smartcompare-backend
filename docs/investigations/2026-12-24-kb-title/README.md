# KB-TITLE: the shop's own words beside each stored price (migration 062)

It changes the database only when the owner applies it in a sitting; merging these
files changes nothing in production.

Files:
- migrations/062_kb_offers_shop_title.sql: three text columns on kb_offers, shop_title,
  shop_option and shop_brand; empty in every row, no default, a length check each; no
  row written. Its assert refuses to commit when anon or authenticated holds a
  privilege on one of them.
- migrations/rollback/062_kb_offers_shop_title.sql: drops the three columns with the
  texts in them.
- APPLY_062_CHECK.sql: one read-only statement, sections K01 to K09, run before and
  after.
- SITTING_062.md: the five owner steps and the undo.
- LOCAL_RUN_062.md: the run on a throwaway local server with invented rows, and its
  results.
- APPLY_062_RECORD.md: written after the sitting only.

Tests: tests/test_kb_title_migration.py: scans of repository files; no database, no
network.

An empty column says only that no text is stored: not read yet, none given, or too long.

What each column is for:
- shop_title: the words a product stands under in the shop. Today only the address of
  the page is kept, and an address often holds no words.
- shop_option: the words of the one option a price belongs to, where a page sells
  several.
- shop_brand: the brand text as the shop gave it, before any house table.

What follows later, each in a change of its own:
- The readers and the page reader fill the three columns behind a switch that is off
  when it is absent. Until then every row keeps them empty.
- The import function of migration 060 names the columns it writes: its rows keep the
  three empty until that function names them too.

This folder is public: it holds names, steps and results only. No host, no address of
any database, no key, no stored row, no name of a person and no count of the live store
is written here.
