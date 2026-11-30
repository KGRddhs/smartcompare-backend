## The switch must not be turned on before INC-M1d2

`ENABLE_MATCH_BASE_GUARDS` is new, **default OFF**, and stays off after this merge. It gets no window before all three of these hold (ruling ORCH-M1D-C):
1. INC-M1d2 is merged. INC-M1d2 narrows G3 for Le-named houses and cologne-native lines, and fixes G1 for a house's own brand-field spellings (both below).
2. The real-title evidence round (switch on against off, the counts stated) includes those shapes.
3. A second adversary is sound.

With the switch off, every verdict is byte-identical to main. This was measured: 946,568 verdict bits a mix over 67,612 stored pairs, plus 5,200 generated cases across 10 off spellings, with `ENABLE_LISTING_MATCH_GUARD` unset and on and with the fold switch on.

## Summary

INC-M1d is an incident data-lane unit (S98-FIX). It covers two pre-existing wrong-accept defects of the base matcher path, live in production today. The switch reader is `price_service.match_base_guards_enabled()`, the house idiom, read per call as the first statement of each guard. With the switch on, the guards only refuse, and only in SELECTION mode and on fragrances.

- **G1, the brand-field alias strip** (`_m1d_brand_names_other_house`, in `_selection_match`). The pair is refused when the listing's brand field shares a word with an alias group whose house the query names, but holds none of that house's whole forms. Examples: Christian Lacroix is not Dior; Paris Corner is not Lancome; Giorgio Beverly Hills is not Armani; Yves Rocher is not Yves Saint Laurent.
  - It never fires on a store name that shares no word, or on an empty brand field. Pin rows for both bounds were committed before G1.
- **G3, the concentration-phrase flanker** (`_m1d_concentration_phrase_differs`): INC-M1b's FX4-1 rule on the base path, symmetric. A Le Parfum, Eau Fraiche or Eau de Cologne flanker named on one side only is refused, and so is a bare Parfum beside an EDT, EDC or EDP label.
- **D2, the same-spelling gender twin, is NOT guarded here.** A pronoun-only guard lost 381 right pairs on the women-default lines. D2 moved whole to INC-M1c with its line-gender data (ruling ORCH-M1D-B). Its rows are a strict xfail.

## G3's switch-ON costs (ruling ORCH-M1D-C: they block every window, not the dark merge)
- **On the stored sets:** 4 right pairs lost (3 Le Male, 1 Y Parfum) and 135 wrong refused.
- **Beyond the stored sets** (the adversary's MAJOR-1, measured on its own shapes):
  - **Le-named houses or lines** beside a spelled-out "Eau de Parfum" on one side only: 66 of 140 base-accepted right pairs refused. The cause: FX4-1 reads "le" plus "parfum" as Le Parfum, and the descriptor keeps no word order.
    - The houses: Le Labo (the whole house), Bvlgari Le Gemme Tygar (a seeded line), JPG Le Beau, Chanel Le Lion, Guerlain Le Petit Robe Noire.
    - Example: "Le Labo Santal 33" | "Le Labo Santal 33 Eau de Parfum 50ml".
  - **Eau-de-Cologne-native lines** whose query omits the label: 52 of 52 refused.
    - The lines: Acqua di Parma Colonia, 4711, Roger Gallet, Hermes colognes, Jo Malone, Guerlain Imperiale, Atelier Cologne.
    - Example: "Acqua di Parma Colonia" | "Acqua di Parma Colonia Eau de Cologne 100ml".

## Stated limits
- **G1's own-brand spellings:** G1 refuses the house's own brand field when it is spelled with a unicode hyphen, "St", a typo, or one group word ("Yves", "Paris"). INC-M1d2 fixes this.
- **"Emporio":** any "Emporio ..." brand counts as an Armani form.
- **Five groups only:** G1 guards only the alias groups that a seeded house names (Dior, Yves Saint Laurent, Armani, Lancome, Versace). The other eight groups need a data-only follow-up.
- **Store names:** G1 cannot tell a store name from a house when the store name shares a guarded group's word (for example "Paris ..." on a Lancome listing).
- **D2 and L-1** (the men's direction, Light Blue): to INC-M1c.
- **Rollback:** use the switch. Reverting the switch-and-G1 commit alone breaks G3, which reads the shared reader.
- **Proof:** a hermetic measurement is not the production proof. A merged unit is "merged, NOT yet proven".

## Evidence
- **RED:** `tests/test_inc_m1d_base_guards.py` failed at base exactly on the RED rows: 92 nodes, AssertionError only. None of the RED pairs was already refused with the listing guard on.
- **At the head:** 266 passed, 8 xfailed (D2 x6 and L-1 x2).
- **INC-M1b's file:** 427 passed, 1 xfailed.
- **With the switch unset:** the 41 real-title matcher suite files gave 1159 passed and 744 passed; the six CLAUDE.md readers 510 passed; the 25 price_service source readers 3056 passed.
- **With the switch on:** G1 and G3 move no real-title suite pin.
- **Mutants:** the GREEN round killed 13 of 13. The adversary's 10 surviving mutants are stated: the reader spelling, the category and mode bounds, and the hyphen split are unpinned. The behaviour is measured right.
- **The adversary (one, combined):**
  - G1's two bounds hold.
  - With the switch on, only `_selection_match` and its three consumers move, always toward a refusal, and only in fragrances.
  - No log line and no network attempt.
- **Rebase:** onto main 3046c652. The unit's diff is unchanged (the same patch-id).
- **The comm set is the seven CI checks.**

## Commits (6, on main 3046c652)
- 763e31c2: the RED rows.
- 432af1a3: the G1 bound pins (store-name brand, empty brand).
- eebd2b45: the switch and G1.
- 72769596: G3 and the CLAUDE.md row.
- fdae73f1: D2 made a strict-xfail limit; CLAUDE.md without G2.
- 1536c1b9: text only. The CLAUDE.md row states G3's switch-ON classes, G1's spellings, "Emporio", and the widened flip rule; the RED file's docstrings are updated.

## Owner steps

None at the merge. The switch stays off.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
