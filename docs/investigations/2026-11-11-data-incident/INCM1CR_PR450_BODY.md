## What

Adds one switch, `ENABLE_MATCH_TWIN_GUARDS` (default off), that makes the price matcher refuse a listing for the other gender's bottle. With the switch off, nothing changes.

Why it is needed: some shops mark the gender only by a letter, "(M)" or "(W)". The matcher reads words, so "Versace Eros EDP" could take "Versace Eros (W) EDP 100ml".

## What it refuses, when on

- A listing whose side is the opposite of the side the query states, by word or by letter.
- For a query that asks for a woman's scent (for example "for Her"): an unmarked listing of five lines that are men's when unmarked (Versace Eros, Creed Aventus, Rasasi Hawas, Montblanc Legend, Armani Acqua di Gio).
- For a query without a gender, on three lines of the gender guard (Versace Eros, Creed Aventus, Dolce & Gabbana Light Blue): a listing marked with the other letter. This part works only while `ENABLE_LISTING_MATCH_GUARD` is on.

Two more rules come with it:

- **Product pages:** a page that lists a refused bottle gives no price.
- **After a refusal:** no 30-day "no genuine price" mark is stored, and a model price without a title is not used.

It only refuses. It adds no accept, no log line, no stored value and no migration.

## Tests

- `tests/test_inc_m1c_r_twin_guards.py`: 202 pass. 32 of its rows fail on main's code and pass with the switch on; the others keep right pairs accepted.
- The neighbour test files: 7,908 pass. One test fails on this machine on main as well (line ends in `test_s81_s07_meas_harness.py`).
- Switch off: 67,612 labelled pairs have main's verdict in three switch mixes.
- In the fix round, 41 of 41 changed versions of the code failed at least one test.

## Limits

- When the two perfumes of a comparison have different bottle sizes, the app looks again for a listing of the other size. That step is unchanged: it can still pick the other gender's bottle or another perfume. The display check hides the first when the query and the title state opposite sides. The whole step is a later unit.
- A listing whose title states no gender is not recognised, and main accepts such listings too. So after a refusal, such a bottle can win the search: the other gender's bottle that main does not show in 18 of 5,000 invented searches. The same searches remove 352 prices of the other gender's bottle and show 147 right prices where main shows none or a model's answer. (Recognising unmarked bottles needs concentration and size data first.)
- For a for-her query on the five lines: a right listing that states neither a word nor a letter is refused, and so is a women's bottle marked PF, P/F, F, or with a W after the size. If the perfume's own page names it without the word, that page gives no price.
- Marks the guard does not read: "PH", and a single letter that does not stand beside the concentration (for example "212 VIP W").
- After a refusal in a search, a right model price without a title is lost too.

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns.
- The switch stays off. It opens in its own window with the owner at their phone, after the saved prices of the test names are cleared.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
