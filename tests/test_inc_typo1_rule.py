"""INC-TYPO1 TYPO-CORRECTION: the rule's rows (spec INC-TYPO1 version 2, section 3.2, with ruling
ORCH-TYPO1-A of section 0b).

The rule R3 (one typed side; the prototype R3b, measured whole) runs against an INJECTED invented
catalogue: Catalogue(CATALOGUE, extra_houses=HOUSES, extra_alias_groups=ALIAS_GROUPS), rows of
(brand, name, concentration, sizes), the invented houses and the one invented alias group added to
the app's own house lists. Catalogue.correct(text) returns (outcome, corrected text or None); the
outcome words are the prototype's (OUTCOMES).

THE ROWS. The 193 invented rows of 25 kinds, each with the outcome the prototype MEASURED (the slot
run of 10 Dec: 88 corrected, 105 left alone as intended, 0 wrong, 0 missed); the step rows (spec 3.2
steps 1 to 11, one at a time), measured the same way on this base; the rows that fail each of the
twelve mutants of the rule (the R3b helper's answer; the review's five among them). No expectation
is computed with the code under test.

RED = fails at the base on an AssertionError only: the module is reached through _mod() inside each
test body (find_spec, then an asserted import), never at collection. PIN = green at the base.

Every house, line and word here is INVENTED; a word that a store may also hold is a generic
dictionary word. Pure ASCII, LF: another script's letter is written <AR:hex> or <U:hex> and built
with chr() by _x().
"""
from __future__ import annotations

import functools
import importlib
import importlib.util
import pathlib
import re

import pytest

MOD = "app.services.typo_correction"

#: The prototype's outcome words (R3b; its "margin" was a measured option, never the rule).
OUTCOMES = frozenset((
    "corrected", "empty", "arabic", "conc_ambiguous", "size_ambiguous", "no_core", "all_known",
    "several_unknown", "digit", "short", "not_plain", "house_like", "no_candidate", "several",
    "short_target", "nohouse_needs_conc_size", "nohouse_not_stated", "conc_disagrees",
    "size_disagrees", "house_ambiguous", "marked_row", "not_display",
))


def _x(text):
    """<AR:hex,...> and <U:hex,...> become the characters (this file stays ASCII)."""
    if not isinstance(text, str):
        return text
    out, i = [], 0
    while i < len(text):
        if text.startswith("<AR:", i) or text.startswith("<U:", i):
            j = text.index(">", i)
            body = text[text.index(":", i) + 1:j]
            out.append("".join(chr(int(h, 16)) for h in body.split(",")))
            i = j + 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


# ------------------------------------------------------------------ the invented catalogue (50 rows)
# (brand, name, concentration, sizes). Rows 29 and 39 to 42 carry an Arabic name, a mis-decoded letter
# pair, an HTML entity, a backslash escape and an accented letter (the marked and display rows).
_CATALOGUE = (
    ("Qamar", "Qamar Zahrat Eau de Parfum 100ml", "EDP", (100, 200)),
    ("Qamar", "Qamar Zahrah EDT 50ml", "EDT", (50,)),
    ("Qamar", "Velmora EDP 100ml", "EDP", (100,)),
    ("Qamar", "Velmora Intense EDP 100ml", "EDP", (100,)),
    ("Qamar", "Qamar Code 21 EDP 100ml", "EDP", (100,)),
    ("Qamar", "Qamar Code 22 EDP 100ml", "EDP", (100,)),
    ("Qamar", "Nur EDP 50ml", "EDP", (50,)),
    ("Bayt Sahra", "Bayt Sahra Tirsana EDP 200ml", "EDP", (200,)),
    ("Bayt Sahra", "Morvelle Parfum 75ml", "Parfum", (75,)),
    ("Bayt Sahra", "Kalindra EDT 100ml", "EDT", (100,)),
    ("Darb Musk", "Fennoria EDP 100ml", "EDP", (100,)),
    ("Darb Musk", "Velmara EDP 100ml", "EDP", (100,)),
    ("Darb Musk", "Sandoriq EDT 100ml", "EDT", (100,)),
    ("Noor Atelier", "Tazrinel EDP 100ml", "EDP", (100,)),
    ("Noor Atelier", "Ombrisca Extrait de Parfum 50ml", "Extrait", (50,)),
    ("Noor Atelier", "Ambrosel EDP", "EDP", (100, 200)),
    ("Lulu Sahil", "Marjaneh EDP 200ml", "EDP", (200,)),
    ("Lulu Sahil", "Qorvenna EDT 100ml", "EDT", (100,)),
    ("Lulu Sahil", "Nadra Velvet EDP 100ml", "EDP", (100,)),
    ("Lulu Sahil", "Ambrosel EDP 100ml", "EDP", (100,)),
    ("Wadi Najm", "Halvaren EDP 100ml", "EDP", (100,)),
    ("Wadi Najm", "Halvaron EDP 100ml", "EDP", (100,)),
    ("Wadi Najm", "Sirocca EDP 100ml", "EDP", (100,)),
    ("Kawkab", "Drimelle EDP 100ml", "EDP", (100,)),
    ("Kawkab", "Selvanta Parfum 50ml", "Parfum", (50,)),
    ("Kawkab", "Ruvo EDP 100ml", "EDP", (100,)),
    ("Kawkab", "Ambrosel EDT 100ml", "EDT", (100,)),
    ("Kawkab", "<AR:0639,0637,0631> <AR:0633,0647,064A,0644> EDP 100ml", "EDP", (100,)),
    ("Ward Fajr", "Pelorina EDP 100ml", "EDP", (100,)),
    ("Ward Fajr", "Pelorina Gift Set", None, (100,)),
    ("Ward Fajr", "Tamsira EDT 100ml", "EDT", (100,)),
    ("Ward Fajr", "Kestrava", None, ()),
    ("Saffa House", "Saffa House Orlinda EDP 100ml", "EDP", (100,)),
    ("Dukkan Rih", "Qamar Narvessa EDP 100ml", "EDP", (100,)),
    ("Kirvash", "Zirvana EDP 100ml", "EDP", (100,)),
    ("Kawkab", "Kirvash Morlenta EDP 100ml", "EDP", (100,)),
    ("Bayt Sahra", "Velzora Qamar EDP 100ml", "EDP", (100,)),
    ("Noor Atelier", "Saliv<U:C3,A9>na EDP 100ml", "EDP", (100,)),
    ("Darb Musk", "Kaliyor&eacute; EDT 100ml", "EDT", (100,)),
    ("Lulu Sahil", "Fenvari<U:5C>u00e1 EDP 100ml", "EDP", (100,)),
    ("Kawkab", "Lumi<U:E8>ra EDP 100ml", "EDP", (100,)),
    ("Wadi Najm", "Kolva EDP 100ml", "EDP", (100,)),
    ("Wadi Najm", "Sarvo EDP 100ml", "EDP", (100,)),
    ("Lulu Sahil", "Sarvon EDP 100ml", "EDP", (100,)),
    ("Tavrin", "Solvane EDP 100ml", "EDP", (100,)),
    ("Ward Fajr", "Tavrin Solvane EDT 50ml", "EDT", (50,)),
    ("Tavrin", "Quenzel EDP 100ml", "EDP", (100,)),
    ("Ward Fajr", "Tavrin Quenzel EDP 100ml", "EDP", (100,)),
    ("Nuqra", "Zahrima EDP 100ml", "EDP", (100,)),
    ("Bayt Sahra", "Velquora Nuqra EDP 100ml", "EDP", (100,)),
)
CATALOGUE = tuple((_x(b), _x(n), c, tuple(s)) for b, n, c, s in _CATALOGUE)

#: The invented LISTED houses (added to the app's three lists) and the one invented alias group.
HOUSES = ("Qamar", "Bayt Sahra", "Darb Musk", "Noor Atelier", "Lulu Sahil", "Wadi Najm", "Kawkab",
          "Ward Fajr", "Saffa House")
ALIAS_GROUPS = (("qmr", "qamar"),)

# ------------------------------------------------------------------ the 193 invented rows
# (id, kind, typed, the corrected text or None, the MEASURED outcome).
ROWS = (
    (1, "M_cs", "Tirsanna EDP 200ml", "Tirsana EDP 200ml", "corrected"),
    (2, "M_cs", "tirsna edp 200 ml", "tirsana edp 200 ml", "corrected"),
    (3, "M_cs", "TIRSENA EDP 200ML", "TIRSANA EDP 200ML", "corrected"),
    (4, "M_cs", "Tirasna Eau de Parfum 200ml", "Tirsana Eau de Parfum 200ml", "corrected"),
    (5, "M_cs", "Morvellle Parfum 75ml", "Morvelle Parfum 75ml", "corrected"),
    (6, "M_cs", "morvele parfum 75 ml", "morvelle parfum 75 ml", "corrected"),
    (7, "M_cs", "MORVALLE PARFUM 75ML", "MORVELLE PARFUM 75ML", "corrected"),
    (8, "M_cs", "Movrelle Parfum 75ml", "Morvelle Parfum 75ml", "corrected"),
    (9, "M_cs", "Kallindra EDT 100ml", "Kalindra EDT 100ml", "corrected"),
    (10, "M_cs", "kalinda edt 100 ml", "kalindra edt 100 ml", "corrected"),
    (11, "M_cs", "KALINDRO EDT 100ML", "KALINDRA EDT 100ML", "corrected"),
    (12, "M_cs", "Klaindra Eau de Toilette 100ml", "Kalindra Eau de Toilette 100ml", "corrected"),
    (13, "M_cs", "Fennorria EDP 100ml", "Fennoria EDP 100ml", "corrected"),
    (14, "M_cs", "fenoria edp 100 ml", "fennoria edp 100 ml", "corrected"),
    (15, "M_cs", "FENNURIA EDP 100ML", "FENNORIA EDP 100ML", "corrected"),
    (16, "M_cs", "Fennoira Eau de Parfum 100ml", "Fennoria Eau de Parfum 100ml", "corrected"),
    (17, "M_cs", "Sandoriqq EDT 100ml", "Sandoriq EDT 100ml", "corrected"),
    (18, "M_cs", "sanoriq edt 100 ml", "sandoriq edt 100 ml", "corrected"),
    (19, "M_cs", "SANDORIK EDT 100ML", "SANDORIQ EDT 100ML", "corrected"),
    (20, "M_cs", "Sadnoriq Eau de Toilette 100ml", "Sandoriq Eau de Toilette 100ml", "corrected"),
    (21, "M_cs", "Tazrinell EDP 100ml", "Tazrinel EDP 100ml", "corrected"),
    (22, "M_cs", "tazrnel edp 100 ml", "tazrinel edp 100 ml", "corrected"),
    (23, "M_cs", "TAZRINAL EDP 100ML", "TAZRINEL EDP 100ML", "corrected"),
    (24, "M_cs", "Tazirnel Eau de Parfum 100ml", "Tazrinel Eau de Parfum 100ml", "corrected"),
    (25, "M_cs", "Ombbrisca Extrait 50ml", "Ombrisca Extrait 50ml", "corrected"),
    (26, "M_cs", "ombrsca extrait 50 ml", "ombrisca extrait 50 ml", "corrected"),
    (27, "M_cs", "OMBRISKA EXTRAIT 50ML", "OMBRISCA EXTRAIT 50ML", "corrected"),
    (28, "M_cs", "Obmrisca Extrait de Parfum 50ml", "Ombrisca Extrait de Parfum 50ml", "corrected"),
    (29, "M_cs", "Marjanehh EDP 200ml", "Marjaneh EDP 200ml", "corrected"),
    (30, "M_cs", "marjane edp 200 ml", "marjaneh edp 200 ml", "corrected"),
    (31, "M_cs", "MARJANAH EDP 200ML", "MARJANEH EDP 200ML", "corrected"),
    (32, "M_cs", "Mrajaneh Eau de Parfum 200ml", "Marjaneh Eau de Parfum 200ml", "corrected"),
    (33, "M_cs", "Qorvennna EDT 100ml", "Qorvenna EDT 100ml", "corrected"),
    (34, "M_cs", "qorvena edt 100 ml", "qorvenna edt 100 ml", "corrected"),
    (35, "M_cs", "KORVENNA EDT 100ML", "QORVENNA EDT 100ML", "corrected"),
    (36, "M_cs", "Qrovenna Eau de Toilette 100ml", "Qorvenna Eau de Toilette 100ml", "corrected"),
    (37, "M_cs", "Sirrocca EDP 100ml", "Sirocca EDP 100ml", "corrected"),
    (38, "M_cs", "siroca edp 100 ml", "sirocca edp 100 ml", "corrected"),
    (39, "M_cs", "SIRUCCA EDP 100ML", "SIROCCA EDP 100ML", "corrected"),
    (40, "M_cs", "Siorcca Eau de Parfum 100ml", "Sirocca Eau de Parfum 100ml", "corrected"),
    (41, "M_cs", "Drimmelle EDP 100ml", "Drimelle EDP 100ml", "corrected"),
    (42, "M_cs", "drimele edp 100 ml", "drimelle edp 100 ml", "corrected"),
    (43, "M_cs", "DRIMALLE EDP 100ML", "DRIMELLE EDP 100ML", "corrected"),
    (44, "M_cs", "Dirmelle Eau de Parfum 100ml", "Drimelle Eau de Parfum 100ml", "corrected"),
    (45, "M_cs", "Selvaanta Parfum 50ml", "Selvanta Parfum 50ml", "corrected"),
    (46, "M_cs", "selvnta parfum 50 ml", "selvanta parfum 50 ml", "corrected"),
    (47, "M_cs", "SELVANTO PARFUM 50ML", "SELVANTA PARFUM 50ML", "corrected"),
    (48, "M_cs", "Slevanta Parfum 50ml", "Selvanta Parfum 50ml", "corrected"),
    (49, "M_cs", "Tamsiira EDT 100ml", "Tamsira EDT 100ml", "corrected"),
    (50, "M_cs", "tamsra edt 100 ml", "tamsira edt 100 ml", "corrected"),
    (51, "M_cs", "TAMSURA EDT 100ML", "TAMSIRA EDT 100ML", "corrected"),
    (52, "M_cs", "Tmasira Eau de Toilette 100ml", "Tamsira Eau de Toilette 100ml", "corrected"),
    (53, "M_owner", "Marjaneb Edp 200ML", "Marjaneh Edp 200ML", "corrected"),
    (54, "M_owner", "Marjanep Edp 200ML", "Marjaneh Edp 200ML", "corrected"),
    (55, "M_owner", "MARJANEO EDP 200ML", "MARJANEH EDP 200ML", "corrected"),
    (56, "M_evidence", "Nadra Velvett EDP 100ml", "Nadra Velvet EDP 100ml", "corrected"),
    (57, "M_evidence", "Pelorna EDP 100ml", "Pelorina EDP 100ml", "corrected"),
    (58, "M_evidence", "Orlinnda EDP 100ml", "Orlinda EDP 100ml", "corrected"),
    (59, "M_evidence", "Velmorra EDP 100ml", "Velmora EDP 100ml", "corrected"),
    (60, "M_evidence", "Kestrawa EDP 100ml", None, "nohouse_not_stated"),
    (61, "M_bare", "Tirsena", None, "nohouse_needs_conc_size"),
    (62, "M_bare", "Fenoria", None, "nohouse_needs_conc_size"),
    (63, "M_bare", "Drimele", None, "nohouse_needs_conc_size"),
    (64, "M_bare", "Ombriska", None, "nohouse_needs_conc_size"),
    (65, "M_bare", "Kalindro", None, "nohouse_needs_conc_size"),
    (66, "M_bare", "Tamsura", None, "nohouse_needs_conc_size"),
    (67, "M_house", "Bayt Sahra Tirsena", "Bayt Sahra Tirsana", "corrected"),
    (68, "M_house", "Darb Musk Fenoria EDP 100ml", "Darb Musk Fennoria EDP 100ml", "corrected"),
    (69, "M_house", "Noor Atelier Ombriska Extrait 50ml", "Noor Atelier Ombrisca Extrait 50ml", "corrected"),
    (70, "M_house", "Qamar Velmorra", "Qamar Velmora", "corrected"),
    (71, "M_house", "Kawkab Ambrossel EDT 100ml", "Kawkab Ambrosel EDT 100ml", "corrected"),
    (72, "M_house", "Noor Atelier Ambrossel EDP 200ml", "Noor Atelier Ambrosel EDP 200ml", "corrected"),
    (73, "M_house", "Wadi Najm Siroca EDP 100 ml", "Wadi Najm Sirocca EDP 100 ml", "corrected"),
    (74, "M_house", "Lulu Sahil Marjanah EDP 200ml", "Lulu Sahil Marjaneh EDP 200ml", "corrected"),
    (75, "M_house", "Ward Fajr Tamsura EDT", "Ward Fajr Tamsira EDT", "corrected"),
    (76, "M_house", "Kawkab Selvanto Parfum 50ml", "Kawkab Selvanta Parfum 50ml", "corrected"),
    (77, "M_house", "Lulu Sahil Nadra Velvett", "Lulu Sahil Nadra Velvet", "corrected"),
    (78, "M_house", "Ward Fajr Kestrawa", "Ward Fajr Kestrava", "corrected"),
    (79, "M_house", "Ward Fajr Pelorna Gift Set", "Ward Fajr Pelorina Gift Set", "corrected"),
    (80, "M_house", "Saffa House Orlinnda EDP 100ml", "Saffa House Orlinda EDP 100ml", "corrected"),
    (81, "K_exact", "Qamar Zahrat EDP 100ml", None, "all_known"),
    (82, "K_exact", "Zahrah EDT 50ml", None, "all_known"),
    (83, "K_exact", "Zahrat", None, "all_known"),
    (84, "K_exact", "Velmora", None, "all_known"),
    (85, "K_exact", "Velmara EDP 100ml", None, "all_known"),
    (86, "K_exact", "Halvaren EDP 100ml", None, "all_known"),
    (87, "K_exact", "Halvaron", None, "all_known"),
    (88, "K_exact", "Tirsana EDP 200ml", None, "all_known"),
    (89, "K_exact", "Qamar Code 21", None, "all_known"),
    (90, "K_exact", "Pelorina Gift Set", None, "all_known"),
    (91, "K_exact", "Kawkab Ambrosel", None, "all_known"),
    (92, "K_exact", "Morvelle Parfum 75ml", None, "all_known"),
    (93, "K_exact", "Kalindra", None, "all_known"),
    (94, "K_exact", "QAMAR ZAHRAT EDP", None, "all_known"),
    (95, "K_exact", "Zahr<U:00E2>t EDP 100ml", None, "all_known"),
    (96, "S_several", "Zahraf EDP 100ml", None, "several"),
    (97, "S_several", "Velmira EDP 100ml", None, "several"),
    (98, "S_several", "Halvaran EDP 100ml", None, "several"),
    (99, "S_several", "Halvarn EDP 100ml", None, "several"),
    (100, "S_several", "Qamar Zahraf EDP 100ml", None, "several"),
    (101, "G_onegroup", "Ambrossel EDP 100ml", None, "house_ambiguous"),
    (102, "G_onegroup", "Ambrossel EDP 200ml", "Ambrosel EDP 200ml", "corrected"),
    (103, "G_onegroup", "Ambrossel EDT 100ml", "Ambrosel EDT 100ml", "corrected"),
    (104, "G_onegroup", "Kawkab Ambrossel EDP 100ml", None, "conc_disagrees"),
    (105, "G_onegroup", "Ambrossel", None, "nohouse_needs_conc_size"),
    (106, "D_digit", "Code 23 EDP 100ml", None, "digit"),
    (107, "D_digit", "Qamar Code 23", None, "digit"),
    (108, "D_digit", "Code 2l EDP 100ml", None, "digit"),
    (109, "D_digit", "Velmora 2 EDP 100ml", None, "digit"),
    (110, "D_digit", "Qamar Code 21 EDP 100ml", None, "all_known"),
    (111, "H_short", "Nurr EDP 50ml", None, "short"),
    (112, "H_short", "Qamar Nurr", None, "short"),
    (113, "H_short", "Ruvoo EDP 100ml", None, "short"),
    (114, "H_short", "Kawkab Ruvvo", None, "short"),
    (115, "H_short", "Zahra EDP 100ml", None, "short"),
    (116, "X_cross", "Qamar Fenoria EDP 100ml", None, "no_candidate"),
    (117, "X_cross", "Kawkab Tirsena EDP 200ml", None, "no_candidate"),
    (118, "X_cross", "Noor Atelier Drimele EDP 100ml", None, "no_candidate"),
    (119, "X_cross", "Wadi Najm Ombriska Extrait 50ml", None, "no_candidate"),
    (120, "X_cross", "Ward Fajr Marjanah EDP 200ml", None, "no_candidate"),
    (121, "X_cross", "Lulu Sahil Sandorik EDT 100ml", None, "no_candidate"),
    (122, "X_cross", "Darb Musk Velmorra EDP 100ml", None, "no_candidate"),
    (123, "X_cross", "Wadi Najm Tirsani EDP 200ml", None, "no_candidate"),
    (124, "X_cross", "Qamar Velmara EDP 100ml", None, "all_known"),
    (125, "X_cross", "Bayt Sahra Velmara", None, "all_known"),
    (126, "C_conc", "Tirsena EDT 200ml", None, "nohouse_not_stated"),
    (127, "C_conc", "Fenoria Parfum 100ml", None, "nohouse_not_stated"),
    (128, "C_conc", "Ombriska EDP 50ml", None, "nohouse_not_stated"),
    (129, "C_conc", "Selvanto EDT 50ml", None, "nohouse_not_stated"),
    (130, "C_conc", "Tamsura EDP 100ml", None, "nohouse_not_stated"),
    (131, "C_conc", "Bayt Sahra Kalindro EDP 100ml", None, "conc_disagrees"),
    (132, "Z_size", "Tirsena EDP 50ml", None, "nohouse_not_stated"),
    (133, "Z_size", "Morvele Parfum 100ml", None, "nohouse_not_stated"),
    (134, "Z_size", "Drimele EDP 30ml", None, "nohouse_not_stated"),
    (135, "Z_size", "Kalindro EDT 200ml", None, "nohouse_not_stated"),
    (136, "Z_size", "Sandorik EDT 75ml", None, "nohouse_not_stated"),
    (137, "Z_size", "Darb Musk Fenoria EDP 50ml", None, "size_disagrees"),
    (138, "A_arabic", "<AR:0639,0637,0631> <AR:0633,0647,064A,0643> EDP 100ml", None, "arabic"),
    (139, "A_arabic", "<AR:0639,0637,0631> <AR:0633,0647,064A,0644>", None, "arabic"),
    (140, "A_arabic", "Tirsena EDP 200ml <AR:0639,0637,0631>", None, "arabic"),
    (141, "A_arabic", "Kawkab <AR:0633,0647,064A,0643>", None, "arabic"),
    (142, "A_arabic", "<AR:0642,0645,0631> Zahrst EDP 100ml", None, "arabic"),
    (143, "L_house", "Kawkabb Drimelle EDP 100ml", None, "house_like"),
    (144, "L_house", "Noor Ateleir Tazrinel EDP 100ml", None, "house_like"),
    (145, "L_house", "Lulu Sahill Marjaneh EDP 200ml", None, "house_like"),
    (146, "L_house", "Bayt Sahraa Tirsana EDP 200ml", None, "house_like"),
    (147, "L_house", "Orlinda Housse EDP 100ml", None, "house_like"),
    (148, "T_two", "Tirsena Morvele EDP 100ml", None, "several_unknown"),
    (149, "T_two", "Fenoria Intens EDP 100ml", None, "several_unknown"),
    (150, "T_two", "Qamar Velmorra Intens EDP 100ml", None, "several_unknown"),
    (151, "N_nocombo", "Velmorra Velvet EDP 100ml", None, "no_candidate"),
    (152, "N_nocombo", "Tirsena Intense EDP 200ml", None, "no_candidate"),
    (153, "N_nocombo", "Pelorna Velvet EDP 100ml", None, "no_candidate"),
    (154, "F_far", "Tirsenna EDP 200ml", None, "no_candidate"),
    (155, "F_far", "Morvalla Parfum 75ml", None, "no_candidate"),
    (156, "F_far", "Fenurria EDP 100ml", None, "no_candidate"),
    (157, "B_ambig", "Tirsena EDP EDT 200ml", None, "conc_ambiguous"),
    (158, "B_ambig", "Tirsena EDP 100ml 200ml", None, "size_ambiguous"),
    (159, "R_limit", "Tirsani EDP 200ml", "Tirsana EDP 200ml", "corrected"),
    (160, "R_limit", "Selvanti Parfum 50ml", "Selvanta Parfum 50ml", "corrected"),
    (161, "H1_listed", "Qamar Narvesa EDP 100ml", "Qamar Narvessa EDP 100ml", "corrected"),
    (162, "H1_listed", "Qamar Narvesa", "Qamar Narvessa", "corrected"),
    (163, "H1_listed", "Dukkan Rih Narvesa", None, "nohouse_needs_conc_size"),
    (164, "H1_listed", "Kawkab Narvesa EDP 100ml", None, "no_candidate"),
    (165, "H1_listed", "Kirvash Zirvanna", None, "nohouse_needs_conc_size"),
    (166, "H1_listed", "Kirvash Zirvanna EDP 100ml", "Kirvash Zirvana EDP 100ml", "corrected"),
    (167, "H1_listed", "Kirvash Morlentta", None, "nohouse_needs_conc_size"),
    (168, "H1_listed", "Kirvash Morlentta EDP 100ml", "Kirvash Morlenta EDP 100ml", "corrected"),
    (169, "H1_listed", "Qamar Velzorra", None, "no_candidate"),
    (170, "H1_listed", "Qamar Velzorra EDP 100ml", None, "no_candidate"),
    (171, "H1_listed", "Bayt Sahra Velzorra", "Bayt Sahra Velzora", "corrected"),
    (172, "H1_listed", "QMR Velmorra", "QMR Velmora", "corrected"),
    (173, "K2_marked", "Salivena EDP 100ml", None, "marked_row"),
    (174, "K2_marked", "Noor Atelier Salivena", None, "marked_row"),
    (175, "K2_marked", "Salivanna EDP 100ml", None, "marked_row"),
    (176, "K2_marked", "Kaliyore EDT 100ml", None, "marked_row"),
    (177, "K2_marked", "Kaliyorr EDT 100ml", None, "marked_row"),
    (178, "K2_marked", "Fenvaria EDP 100ml", None, "marked_row"),
    (179, "K2_marked", "Fenvarri EDP 100ml", None, "marked_row"),
    (180, "K3_display", "Lumierra EDP 100ml", None, "not_display"),
    (181, "M9_mutant", "Tirsena Tirsena EDP 200ml", None, "not_plain"),
    (182, "M9_mutant", "Ward Fajr Kestrawa EDP 100ml", "Ward Fajr Kestrava EDP 100ml", "corrected"),
    (183, "M9_mutant", "Tirsena EDP", None, "nohouse_needs_conc_size"),
    (184, "M9_mutant", "Tirsena 200ml", None, "nohouse_needs_conc_size"),
    (185, "M9_mutant", "Kolvva EDP 100ml", None, "short_target"),
    (186, "M9_mutant", "Sarvoe EDP 100ml", None, "several"),
    (187, "B3_drop", "Dukkan Rih Narvesa EDP 100ml", "Dukkan Rih Narvessa EDP 100ml", "corrected"),
    (188, "B3_drop", "Tavrin Solvanne EDP 100ml", "Tavrin Solvane EDP 100ml", "corrected"),
    (189, "B3_drop", "Tavrin Solvanne EDT 50ml", "Tavrin Solvane EDT 50ml", "corrected"),
    (190, "B3_drop", "Tavrin Quenzell EDP 100ml", None, "house_ambiguous"),
    (191, "B3_drop", "Tavrin Solvanne", None, "nohouse_needs_conc_size"),
    (192, "B3_drop", "Nuqra Velquorra EDP 100ml", "Nuqra Velquora EDP 100ml", "corrected"),
    (193, "B3_drop", "Nuqra Velquorra", None, "nohouse_needs_conc_size"),
)

# ------------------------------------------------------------------ the mutants and the rows that fail each
# The twelve mutants of the rule (the R3b helper's answer, mutants_out); the review's five are
# house_brand_only, first_span, agree_strict, evidence_or and w_min5.
MUTANT_ROWS = {
    # R3b: a typed word held by a product's own brand counts as evidence
    "brand_drop_is_evidence": (163, 165),
    # review: a typed house read in the brand only (a shop-branded row whose name starts with the house)
    "house_brand_only": (161, 162, 172),
    # review: "stands once" replaced by the first occurrence (u typed twice in one side)
    "first_span": (181,),
    # review: step 8's "or the product states none" dropped
    "agree_strict": (182,),
    # review: the evidence weakened to a concentration OR a size
    "evidence_or": (183, 184),
    # review: a 5-letter target accepted (a 6-letter u one insertion from a 5-letter word)
    "w_min5": (185,),
    # the full run's class: only neighbours of 6 letters or more counted (R, not R2)
    "count_all_off": (186,),
    # R3: every stored brand string read as a typed house
    "r3_stored_brands_are_houses": (163, 165, 167, 169, 170, 172, 190, 191, 193),
    # R3: the alias groups dropped from the listed houses
    "r3_no_alias": (172,),
    # R3: the name-start clause of a shop-branded row dropped
    "r3_no_name_start": (161, 162),
    # R3: the marked-row stop of step 10 dropped
    "r3_no_marked_check": (176, 177, 178, 179),
    # R3: the clean display word of step 10 dropped
    "r3_no_display_check": (180,),
}
REVIEW_FIVE = frozenset(("house_brand_only", "first_span", "agree_strict", "evidence_or", "w_min5"))

# ------------------------------------------------------------------ the step rows (spec 3.2, one step at a time)
# (step, label, typed, MEASURED outcome, the corrected text or None); the injected catalogue above.
STEP_ROWS = (
    (1, "empty", "", "empty", None),
    (1, "blank", "   ", "empty", None),
    (1, "latin control", "Tirsena EDP 200ml", "corrected", "Tirsana EDP 200ml"),
    (1, "one arabic letter", "Tirsena EDP 200ml <U:0627>", "arabic", None),
    (2, "two concentrations", "Tirsena EDP EDT 200ml", "conc_ambiguous", None),
    (2, "two sizes", "Tirsena EDP 100ml 200ml", "size_ambiguous", None),
    (2, "facts only", "EDP 200ml", "no_core", None),
    (2, "punctuation only", "!!!", "no_core", None),
    (2, "a listed house only", "Bayt Sahra", "no_core", None),
    (2, "a listed house and facts", "Bayt Sahra EDP 200ml", "no_core", None),
    (2, "audience and for dropped", "Tirsena for women EDP 200ml", "corrected", "Tirsana for women EDP 200ml"),
    (2, "pour and audience dropped", "Tirsena pour femme EDP 200ml", "corrected", "Tirsana pour femme EDP 200ml"),
    (2, "size in fluid ounces", "Tirsena EDP 6.8oz", "corrected", "Tirsana EDP 6.8oz"),
    (2, "size before the concentration", "Tirsena 200 ml EDP", "corrected", "Tirsana 200 ml EDP"),
    (2, "long concentration", "Tirsena Eau de Parfum 200ml", "corrected", "Tirsana Eau de Parfum 200ml"),
    (3, "all known", "Tirsana EDP 200ml", "all_known", None),
    (3, "all known with its house", "Bayt Sahra Tirsana EDP 200ml", "all_known", None),
    (3, "another house's known words", "Darb Musk Velmara EDP 100ml", "all_known", None),
    (3, "two unknown words", "Tirsena Morvele EDP 100ml", "several_unknown", None),
    (3, "an unknown number and an unknown word", "Tirsena 12345 EDP 200ml", "several_unknown", None),
    (4, "a digit inside u", "Tirsen4 EDP 200ml", "digit", None),
    (4, "a number", "12345", "digit", None),
    (4, "another number of a line", "Code 23 EDP 100ml", "digit", None),
    (4, "five letters", "Zahra EDP 100ml", "short", None),
    (4, "u twice", "Tirsena EDP 200ml Tirsena", "not_plain", None),
    (4, "u with an accented letter", "Tirs<U:00E9>na EDP 200ml", "not_plain", None),
    (4, "one step from a listed house", "Kawkabb Drimelle EDP 100ml", "house_like", None),
    (4, "one step from an alias word", "Qamarr Velmora", "house_like", None),
    (4, "one step from a stored brand word", "Kirvashh Zirvana EDP 100ml", "house_like", None),
    (5, "no product holds the other word", "Velmorra Velvet EDP 100ml", "no_candidate", None),
    (5, "two steps away", "Tirsenaa EDP 200ml", "no_candidate", None),
    (5, "another house's word under a typed house", "Qamar Fenoria EDP 100ml", "no_candidate", None),
    (6, "two near words", "Zahraf EDP 100ml", "several", None),
    (6, "a five-letter near word", "Kolvva EDP 100ml", "short_target", None),
    (6, "a five-letter and a six-letter near word", "Sarvoe EDP 100ml", "several", None),
    (7, "bare", "Tirsena", "nohouse_needs_conc_size", None),
    (7, "a concentration only", "Tirsena EDP", "nohouse_needs_conc_size", None),
    (7, "a size only", "Tirsena 200ml", "nohouse_needs_conc_size", None),
    (7, "facts no product states", "Tirsena EDP 50ml", "nohouse_not_stated", None),
    (7, "a typed listed house", "Bayt Sahra Tirsena", "corrected", "Bayt Sahra Tirsana"),
    (7, "a typed listed house in capitals", "BAYT SAHRA TIRSENA", "corrected", "BAYT SAHRA TIRSANA"),
    (7, "an unlisted brand is no evidence", "Dukkan Rih Narvesa", "nohouse_needs_conc_size", None),
    (8, "the concentration disagrees", "Bayt Sahra Kalindro EDP 100ml", "conc_disagrees", None),
    (8, "the size disagrees", "Darb Musk Fenoria EDP 50ml", "size_disagrees", None),
    (8, "the product states none", "Ward Fajr Kestrawa EDP 100ml", "corrected", "Ward Fajr Kestrava EDP 100ml"),
    (9, "two house groups state the facts", "Ambrossel EDP 100ml", "house_ambiguous", None),
    (9, "one house states the facts", "Ambrossel EDP 200ml", "corrected", "Ambrosel EDP 200ml"),
    (10, "a marked row", "Salivanna EDP 100ml", "marked_row", None),
    (10, "no plain display word", "Lumierra EDP 100ml", "not_display", None),
    (11, "insertion", "Tirsanna EDP 200ml", "corrected", "Tirsana EDP 200ml"),
    (11, "deletion in lower case", "tirsna edp 200 ml", "corrected", "tirsana edp 200 ml"),
    (11, "substitution in capitals", "TIRSENA EDP 200ML", "corrected", "TIRSANA EDP 200ML"),
    (11, "first letter upper", "TiRsEnA EDP 200ml", "corrected", "Tirsana EDP 200ml"),
    (11, "first letter lower", "tIRSENA EDP 200ml", "corrected", "tirsana EDP 200ml"),
    (11, "spaces kept", "Tirsena  EDP  200ml", "corrected", "Tirsana  EDP  200ml"),
    (11, "punctuation kept", "Tirsena, EDP 200ml!", "corrected", "Tirsana, EDP 200ml!"),
    (11, "the sanitised backticks kept", "Tirsena EDP 200ml ` ` `", "corrected", "Tirsana EDP 200ml ` ` `"),
    (11, "words after the size kept", "Morvele Parfum 75ml for women", "corrected",
     "Morvelle Parfum 75ml for women"),
)

#: Every code point range the rule reads as Arabic script (first and last of each).
ARABIC_POINTS = (0x0600, 0x06FF, 0x0750, 0x077F, 0x08A0, 0x08FF, 0xFB50, 0xFDFF, 0xFE70, 0xFEFF)
#: Words a correction never edits: the concentrations, the size unit and the invented houses.
_FACT_WORDS = frozenset(("edp", "edt", "parfum", "extrait", "eau", "de", "toilette", "ml", "oz"))
_PIECES = re.compile(r"[A-Za-z]+|[^A-Za-z]+")


# ------------------------------------------------------------------ the RED helpers
def _mod():
    try:
        spec = importlib.util.find_spec(MOD)
    except (ImportError, ValueError):
        spec = None
    assert spec is not None, "app/services/typo_correction.py is absent (INC-TYPO1)"
    return importlib.import_module(MOD)


@functools.lru_cache(maxsize=None)
def _cat():
    mod = _mod()
    assert hasattr(mod, "Catalogue"), "typo_correction.Catalogue is absent"
    return mod.Catalogue(CATALOGUE, extra_houses=HOUSES, extra_alias_groups=ALIAS_GROUPS)


def _correct(text):
    got = _cat().correct(text)
    assert isinstance(got, tuple) and len(got) == 2, got
    return got


def _row_id(row):
    return "r%03d_%s" % (row[0], row[1])


def _step_id(row):
    return "s%02d_%s" % (row[0], re.sub(r"[^a-z0-9]+", "_", row[1].lower()).strip("_"))


# ======================================================================= the 193 invented rows
@pytest.mark.parametrize("row", ROWS, ids=[_row_id(r) for r in ROWS])
def test_red_invented_row(row):
    """Each invented row: the measured outcome and, when corrected, the measured text."""
    rid, kind, typed, want_text, outcome = row
    got = _correct(_x(typed))
    assert got == (outcome, _x(want_text)), (rid, kind, got)


# ======================================================================= the steps one at a time
@pytest.mark.parametrize("row", STEP_ROWS, ids=[_step_id(r) for r in STEP_ROWS])
def test_red_step_alone(row):
    """Spec 3.2 steps 1 to 11: each row stops at (or passes) one step; the step and its word."""
    step, label, typed, outcome, want_text = row
    got = _correct(_x(typed))
    assert got == (outcome, _x(want_text)), (step, label, got)


def test_red_odd_inputs_never_raise():
    """Step 1: no text is 'empty'; nothing typed makes the rule raise."""
    for text, outcome in ((None, "empty"), ("", "empty"), (" " * 3, "empty"), ("!!!", "no_core"),
                          ("12345", "digit"), ("Tirsena 12345 EDP 200ml", "several_unknown")):
        assert _correct(text) == (outcome, None), text


def test_red_arabic_script_is_never_corrected():
    """Step 1: one letter of any Arabic range anywhere in the side stops the rule ('arabic')."""
    rows = [r for r in ROWS if r[1] == "A_arabic"]
    assert len(rows) == 5
    for row in rows:
        assert _correct(_x(row[2])) == ("arabic", None), row[0]
    assert _correct("Tirsena EDP 200ml") == ("corrected", "Tirsana EDP 200ml")
    for point in ARABIC_POINTS:
        assert _correct("Tirsena EDP 200ml " + chr(point)) == ("arabic", None), hex(point)
        assert _correct(chr(point) + " Tirsena EDP 200ml") == ("arabic", None), hex(point)


def test_red_an_edit_is_one_plain_word_never_a_digit_house_size_or_concentration():
    """Steps 4 and 11: a correction changes ONE letters-only word of 6 or more letters; every
    digit, size, concentration and house word, and every other character, stays as typed."""
    house_words = {w.lower() for h in HOUSES for w in h.split()} | {m for g in ALIAS_GROUPS for m in g}
    typed_all = [r[2] for r in ROWS if r[4] == "corrected"] + [r[2] for r in STEP_ROWS if r[3] == "corrected"]
    assert len(typed_all) == 88 + 19
    for typed in typed_all:
        text = _x(typed)
        outcome, fixed = _correct(text)
        assert outcome == "corrected" and isinstance(fixed, str), (typed, outcome)
        a, b = _PIECES.findall(text), _PIECES.findall(fixed)
        assert len(a) == len(b), (typed, fixed)
        diff = [k for k in range(len(a)) if a[k] != b[k]]
        assert len(diff) == 1, (typed, fixed)
        old, new = a[diff[0]], b[diff[0]]
        assert old.isalpha() and new.isalpha() and len(old) >= 6, (typed, fixed)
        assert old.lower() not in house_words and old.lower() not in _FACT_WORDS, (typed, fixed)
        assert [p for p in a if not p.isalpha()] == [p for p in b if not p.isalpha()], (typed, fixed)


def test_red_the_case_pattern_of_the_typed_word_over_the_display_word():
    """Step 11: capitals stay capitals, a leading capital stays one, lower case stays lower."""
    for typed, fixed in (("TIRSENA EDP 200ML", "TIRSANA EDP 200ML"), ("Tirsena EDP 200ml", "Tirsana EDP 200ml"),
                         ("tirsena EDP 200ml", "tirsana EDP 200ml"), ("TiRsEnA EDP 200ml", "Tirsana EDP 200ml"),
                         ("tIRSENA EDP 200ml", "tirsana EDP 200ml"), ("MORVELE PARFUM 75ML", "MORVELLE PARFUM 75ML")):
        assert _correct(typed) == ("corrected", fixed), typed


# ======================================================================= the mutants
@pytest.mark.parametrize("mutant", sorted(MUTANT_ROWS))
def test_red_mutant_rows(mutant):
    """The rows that fail the named mutant of the rule: each keeps its measured outcome and text."""
    by_id = {r[0]: r for r in ROWS}
    for rid in MUTANT_ROWS[mutant]:
        _rid, kind, typed, want_text, outcome = by_id[rid]
        assert _correct(_x(typed)) == (outcome, _x(want_text)), (mutant, rid, kind)


# ======================================================================= PIN rows (green at the base)
def test_pin_the_tables():
    """The tables of this file: 193 rows of 25 kinds (88 corrected), the step rows of steps 1 to
    11, twelve mutants each with a row (the review's five among them), 50 catalogue rows."""
    assert [r[0] for r in ROWS] == list(range(1, 194))
    assert len({r[1] for r in ROWS}) == 25
    assert sum(1 for r in ROWS if r[4] == "corrected") == 88
    assert all((r[3] is None) == (r[4] != "corrected") for r in ROWS)
    assert all(r[4] in OUTCOMES for r in ROWS)
    assert all(r[3] in OUTCOMES and (r[4] is None) == (r[3] != "corrected") for r in STEP_ROWS)
    assert sorted({r[0] for r in STEP_ROWS}) == list(range(1, 12))
    assert len(MUTANT_ROWS) == 12 and REVIEW_FIVE <= set(MUTANT_ROWS)
    ids = {r[0] for r in ROWS}
    assert all(rows and set(rows) <= ids for rows in MUTANT_ROWS.values())
    assert len(CATALOGUE) == 50 and len(HOUSES) == 9
    assert all(b < 128 for b in pathlib.Path(__file__).read_bytes())


def test_pin_the_helpers_the_rule_reads():
    """The module reads these lazily and edits none of them (spec 3.1); the invented houses and
    alias words are in none of the app's lists (they are houses here only because injected)."""
    from app.services import price_service as ps
    from app.services import stored_price_fallback as sv

    for name in ("_fold", "_tokens", "_occurs", "_sizes", "_conc_labels", "_audience_words", "_core",
                 "_known_runs", "_alias_groups", "_brand_parts", "_own", "_WORD_RE", "SV0_FOR_WORDS",
                 "SV0_PADDING_WORDS", "SV0_PRODUCTS_TABLE", "SV0_VARIANTS_TABLE"):
        assert hasattr(sv, name), name
    for name in ("_BRAND_ALIAS_GROUPS", "FRAGRANCE_BRAND_KEYWORDS", "PREMIUM_FRAGRANCE_BRAND_KEYWORDS",
                 "BUDGET_FRAGRANCE_BRAND_KEYWORDS", "_CONCENTRATION_PATTERNS", "_SIZE_ML_RE", "_SIZE_OZ_RE",
                 "_fold_identity"):
        assert hasattr(ps, name), name
    known = set(sv._known_runs(ps))
    for house in HOUSES:
        assert tuple(sv._tokens(ps, house)) not in known, house
    members = {m for g in sv._alias_groups(ps) for m in g}
    assert not ({m for g in ALIAS_GROUPS for m in g} & members)


# ======================================================================= FIX1: the adversary's rows (B1, B2, M1)
# Their OWN small invented catalogue and their own Catalogue instance: the shared CATALOGUE and the 251 rows
# above are untouched. B1: a stored name holding |, U+00BB or :: before its words (the house fold drops what
# follows, so a stored product typed exactly was corrected to another house's product). B2: a typed word glued
# to a letter the fold keeps (Greek, Cyrillic, U+00D8, U+00DF, the dotless i, an accented copy) was corrected on
# its Latin part only. Outcomes MEASURED on the fixed rule (probe, 10 Dec); the GREEN rule c820a207 corrects
# every red row wrongly or misses it. Invented names only; another script's letter is built by _x().
ADV_CATALOGUE = tuple((_x(b), _x(n), c, tuple(s)) for b, n, c, s in (
    ("Velkari", "Velkari | Fenvoral EDP 100ml", "EDP", (100,)),
    ("Nuvela", "Nuvela <U:BB> Kestorel EDT 100ml", "EDT", (100,)),
    ("Grevane", "Grevane :: Sorvane EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Fenvoril EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Kestorell EDT 100ml", "EDT", (100,)),
    ("Dorvan", "Sorvana EDP 100ml", "EDP", (100,)),
    ("Velkari", "Velkari Tirsana EDP 200ml", "EDP", (200,)),
    ("Zorbel", "Irsana EDP 200ml", "EDP", (200,)),
    ("Dorvan", "Ombrisca Extrait 50ml", "Extrait", (50,)),
    ("Dorvan", "Kelmora Parfum 75ml", "Parfum", (75,)),
))
ADV_HOUSES = ("Velkari", "Dorvan", "Nuvela", "Grevane")

# (id, finding, typed, MEASURED outcome, the corrected text or None)
ADV_ROWS = (
    ("b1_pipe_typed_exactly", "B1", "Fenvoral EDP 100ml", "all_known", None),
    ("b1_guillemet_typed_exactly", "B1", "Kestorel EDT 100ml", "all_known", None),
    ("b1_colons_typed_exactly", "B1", "Sorvane EDP 100ml", "all_known", None),
    ("b1_one_step_from_both", "B1", "Fenvorel EDP 100ml", "several", None),
    ("b1_typed_house", "B1", "Velkari Fenvorall EDP 100ml", "corrected", "Velkari Fenvoral EDP 100ml"),
    ("b2_greek_capital_tau", "B2", "<U:3A4>irsena EDP 200ml", "not_plain", None),
    ("b2_cyrillic_capital_te", "B2", "<U:422>irsena EDP 200ml", "not_plain", None),
    ("b2_o_with_stroke", "B2", "<U:D8>mbrisca Extrait 50ml", "not_plain", None),
    ("b2_sharp_s_after", "B2", "Tirsena<U:DF> EDP 200ml", "not_plain", None),
    ("b2_sharp_s_before", "B2", "<U:DF>Tirsena EDP 200ml", "not_plain", None),
    ("b2_dotless_i", "B2", "Kelmorr<U:131> Parfum 75ml", "not_plain", None),
    ("b2_accented_copy", "B2", "Tirs<U:E9>na Tirsena EDP 200ml", "not_plain", None),
    ("b2_copy_after_a_pipe", "B2", "Tirs<U:E9>na EDP 200ml | Tirsena", "not_plain", None),
)
# (id, typed, MEASURED outcome, the corrected text): held by the GREEN rule and by the fixed one
ADV_CONTROLS = (
    ("glued_to_its_size", "Tirsena200ml EDP", "corrected", "Tirsana200ml EDP"),
    ("capitals", "TIRSENA EDP 200ML", "corrected", "TIRSANA EDP 200ML"),
    ("plain_letters", "Kelmorra Parfum 75ml", "corrected", "Kelmora Parfum 75ml"),
)


# M1 (ruling ORCH-TYPO1-B): a typed listed run that is ONLY an alias member of the app's own lists (here
# "paris", a word of the app's alias groups) names no house by itself: step 9 (one house group) runs too.
# Its own catalogue on the app's lists alone (no injected house).
M1_CATALOGUE = (
    ("Velkari Paris", "Meltrava EDP 100ml", "EDP", (100,)),
    ("Zorbel", "Paris Zandira EDP 100ml", "EDP", (100,)),
    ("Velkari Paris", "Zandira EDT 50ml", "EDT", (50,)),
)
# (id, typed, MEASURED outcome, the corrected text or None)
M1_ROWS = (("m1_alias_word_of_two_house_groups", "Paris Zandiro", "house_ambiguous", None),)
M1_CONTROLS = (("m1_alias_word_of_one_house_group", "Paris Meltravo", "corrected", "Paris Meltrava"),)


@functools.lru_cache(maxsize=None)
def _adv_cat():
    mod = _mod()
    assert hasattr(mod, "Catalogue"), "typo_correction.Catalogue is absent"
    return mod.Catalogue(ADV_CATALOGUE, extra_houses=ADV_HOUSES)


def _adv_correct(text):
    got = _adv_cat().correct(text)
    assert isinstance(got, tuple) and len(got) == 2, got
    return got


@pytest.mark.parametrize("row", ADV_ROWS, ids=[r[0] for r in ADV_ROWS])
def test_red_adversary_row(row):
    """FIX1: B1, a stored product typed exactly is all_known (never corrected to another house's product);
    B2, a word glued to a letter the fold keeps does not stand as a plain Latin word (not_plain)."""
    rid, finding, typed, outcome, want = row
    got = _adv_correct(_x(typed))
    assert got == (outcome, _x(want)), (rid, finding, got)


@pytest.mark.parametrize("row", ADV_CONTROLS, ids=[r[0] for r in ADV_CONTROLS])
def test_pin_adversary_control(row):
    """FIX1 controls: a word glued to its size, capitals and a plain misspelling are still corrected right."""
    rid, typed, outcome, want = row
    assert _adv_correct(_x(typed)) == (outcome, _x(want)), rid


@functools.lru_cache(maxsize=None)
def _m1_cat():
    mod = _mod()
    assert hasattr(mod, "Catalogue"), "typo_correction.Catalogue is absent"
    return mod.Catalogue(M1_CATALOGUE)


@pytest.mark.parametrize("row", M1_ROWS, ids=[r[0] for r in M1_ROWS])
def test_red_m1_row(row):
    """M1 (ruling ORCH-TYPO1-B): a word of two house groups, typed under a house that is only an alias member,
    is not corrected (step 9 runs)."""
    rid, typed, outcome, want = row
    got = _m1_cat().correct(typed)
    assert tuple(got) == (outcome, want), (rid, got)


@pytest.mark.parametrize("row", M1_CONTROLS, ids=[r[0] for r in M1_CONTROLS])
def test_pin_m1_control(row):
    """M1 control: a word of one house group, typed under the same alias-only house with no facts, is still
    corrected (the typed house stays the evidence)."""
    rid, typed, outcome, want = row
    assert tuple(_m1_cat().correct(typed)) == (outcome, want), rid


def test_pin_m1_premise():
    """The M1 rows rest on the app's own lists: "paris" is the run of an alias member and is in none of the
    three house lists."""
    from app.services import price_service as ps
    from app.services import stored_price_fallback as sv

    alias = {tuple(sv._tokens(ps, m)) for g in sv._alias_groups(ps) for m in g}
    assert ("paris",) in alias
    assert ("paris",) not in set(sv._known_runs(ps))


def test_pin_the_adversary_tables():
    """The FIX1 tables: their own catalogues (10 rows for B1 and B2, 3 for M1); the shared tables keep their
    sizes; unique ids; outcome words of the prototype; a text exactly when corrected."""
    assert len(ADV_CATALOGUE) == 10 and len(CATALOGUE) == 50 and len(ROWS) == 193 and len(STEP_ROWS) == 58
    assert len(M1_CATALOGUE) == 3
    ids = [r[0] for r in ADV_ROWS] + [r[0] for r in ADV_CONTROLS] + [r[0] for r in M1_ROWS + M1_CONTROLS]
    assert len(ids) == len(set(ids))
    assert all(r[3] in OUTCOMES and (r[4] is None) == (r[3] != "corrected") for r in ADV_ROWS)
    assert all(r[2] in OUTCOMES and (r[3] is None) == (r[2] != "corrected") for r in M1_ROWS + M1_CONTROLS)
    assert all(r[2] == "corrected" and r[3] for r in ADV_CONTROLS)
    assert {r[1] for r in ADV_ROWS} == {"B1", "B2"}


# ======================================================================= FIX2: the re-check's rows (R1, R5)
# Their OWN small invented catalogue: the shared tables, the FIX1 tables and the 269 rows above are untouched.
# R1: the house fold drops the trade, registered and copyright marks, lower-cases, NFKD-folds and drops the
# combining marks BEFORE it cuts at |, U+00BB or ::, so it also cuts at U+FF5C, at a pair of U+FF1A, U+FE55 or
# U+FE13, at U+2A74 (NFKD "::="), at ":" + a combining mark + ":" and at ":" + U+2122 + ":". FIX1's rule read
# none of them: a stored product behind one, typed exactly, was corrected to another house's product, and a
# typed copy after one was edited. R5: a combining mark right after the typed word is glued to it (the
# decomposed accent moved onto the new letter). Outcomes MEASURED on the fixed rule (probe, 10 Dec); FIX1's
# rule 522ef44b corrects every red row. Invented names only; another script's character is built by _x().
R1_CATALOGUE = tuple((_x(b), _x(n), c, tuple(s)) for b, n, c, s in (
    ("Velkari", "Velkari <U:FF5C> Fenvoral EDP 100ml", "EDP", (100,)),
    ("Grevane", "Grevane <U:FF1A,FF1A> Sorvane EDP 100ml", "EDP", (100,)),
    ("Ostrel", "Ostrel <U:FE55,FE55> Marvenis EDP 100ml", "EDP", (100,)),
    ("Pellavo", "Pellavo <U:FE13,FE13> Quintera EDT 100ml", "EDT", (100,)),
    ("Brisane", "Brisane <U:2A74> Lumerio EDP 100ml", "EDP", (100,)),
    ("Nuvela", "Nuvela :<U:301>: Kestorel EDT 100ml", "EDT", (100,)),
    ("Halvore", "Halvore :<U:2122>: Tamberos EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Fenvoril EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Sorvana EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Marvenil EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Quintero EDT 100ml", "EDT", (100,)),
    ("Dorvan", "Lumeria EDP 100ml", "EDP", (100,)),
    ("Dorvan", "Kestorell EDT 100ml", "EDT", (100,)),
    ("Dorvan", "Tamberas EDP 100ml", "EDP", (100,)),
    ("Velkari", "Velkari Tirsana EDP 200ml", "EDP", (200,)),
))
R1_HOUSES = ("Velkari", "Dorvan", "Grevane", "Ostrel", "Pellavo", "Brisane", "Nuvela", "Halvore")

# (id, finding, typed, MEASURED outcome, the corrected text or None)
R1_ROWS = (
    ("r1_fullwidth_bar_typed_exactly", "R1", "Fenvoral EDP 100ml", "all_known", None),
    ("r1_fullwidth_colons_typed_exactly", "R1", "Sorvane EDP 100ml", "all_known", None),
    ("r1_small_colons_typed_exactly", "R1", "Marvenis EDP 100ml", "all_known", None),
    ("r1_vertical_colons_typed_exactly", "R1", "Quintera EDT 100ml", "all_known", None),
    ("r1_double_colon_equals_typed_exactly", "R1", "Lumerio EDP 100ml", "all_known", None),
    ("r1_colon_mark_colon_typed_exactly", "R1", "Kestorel EDT 100ml", "all_known", None),
    ("r1_colon_trade_mark_colon_typed_exactly", "R1", "Tamberos EDP 100ml", "all_known", None),
    ("r1_copy_after_a_fullwidth_bar", "R1", "Tirs<U:E9>na EDP 200ml <U:FF5C> Tirsena", "not_plain", None),
    ("r1_copy_after_fullwidth_colons", "R1", "Tirs<U:E9>na EDP 200ml <U:FF1A,FF1A> Tirsena", "not_plain", None),
    ("r1_copy_after_double_colon_equals", "R1", "Tirs<U:E9>na EDP 200ml <U:2A74> Tirsena", "not_plain", None),
    ("r1_copy_after_colon_mark_colon", "R1", "Tirs<U:E9>na EDP 200ml :<U:301>: Tirsena", "not_plain", None),
    ("r1_copy_after_colon_trade_mark_colon", "R1", "Tirs<U:E9>na EDP 200ml :<U:2122>: Tirsena", "not_plain", None),
)
R5_ROWS = (
    ("r5_decomposed_acute_after", "R5", "Tirsena<U:301> EDP 200ml", "not_plain", None),
    ("r5_enclosing_mark_after", "R5", "Tirsena<U:20DD> EDP 200ml", "not_plain", None),
)
# (id, typed, MEASURED outcome, the corrected text or None): held by FIX1's rule and by the fixed one
R1_CONTROLS = (
    ("r1_plain_misspelling", "Tirsena EDP 200ml", "corrected", "Tirsana EDP 200ml"),
    ("r1_next_to_a_name_behind_a_bar", "Fenvorill EDP 100ml", "corrected", "Fenvoril EDP 100ml"),
    ("r1_one_colon_typed", "Tirsena: EDP 200ml", "corrected", "Tirsana: EDP 200ml"),
)
R5_CONTROLS = (
    ("r5_precomposed_acute", "Tirsen<U:E1> EDP 200ml", "not_plain", None),
    ("r5_mark_before_the_word", "<U:301>Tirsena EDP 200ml", "corrected", "<U:301>Tirsana EDP 200ml"),
)


@functools.lru_cache(maxsize=None)
def _r1_cat():
    mod = _mod()
    assert hasattr(mod, "Catalogue"), "typo_correction.Catalogue is absent"
    return mod.Catalogue(R1_CATALOGUE, extra_houses=R1_HOUSES)


@pytest.mark.parametrize("row", R1_ROWS + R5_ROWS, ids=[r[0] for r in R1_ROWS + R5_ROWS])
def test_red_recheck_row(row):
    """FIX2: R1, a stored product behind any separator the house fold cuts at, typed exactly, is all_known, and a
    typed copy after such a separator is never edited (not_plain); R5, a word with a combining mark glued after
    it does not stand as a plain Latin word (not_plain)."""
    rid, finding, typed, outcome, want = row
    got = _r1_cat().correct(_x(typed))
    assert tuple(got) == (outcome, _x(want)), (rid, finding, got)


@pytest.mark.parametrize("row", R1_CONTROLS + R5_CONTROLS, ids=[r[0] for r in R1_CONTROLS + R5_CONTROLS])
def test_pin_recheck_control(row):
    """FIX2 controls: a plain misspelling, a misspelling next to a name behind a full-width bar, one colon, a
    precomposed accent and a mark before the word are decided as before."""
    rid, typed, outcome, want = row
    assert tuple(_r1_cat().correct(_x(typed))) == (outcome, _x(want)), rid


def test_pin_the_recheck_tables():
    """The FIX2 tables: their own catalogue (15 rows) and houses, none of them in the app's lists; the shared and
    FIX1 tables keep their sizes; unique ids; outcome words of the prototype; a text exactly when corrected."""
    from app.services import price_service as ps
    from app.services import stored_price_fallback as sv

    assert len(R1_CATALOGUE) == 15 and len(ADV_CATALOGUE) == 10 and len(M1_CATALOGUE) == 3
    assert len(CATALOGUE) == 50 and len(ROWS) == 193 and len(STEP_ROWS) == 58
    rows, controls = R1_ROWS + R5_ROWS, R1_CONTROLS + R5_CONTROLS
    ids = [r[0] for r in rows + controls] + [r[0] for r in ADV_ROWS + ADV_CONTROLS + M1_ROWS + M1_CONTROLS]
    assert len(ids) == len(set(ids))
    assert all(r[3] in OUTCOMES and (r[4] is None) == (r[3] != "corrected") for r in rows)
    assert all(r[2] in OUTCOMES and (r[3] is None) == (r[2] != "corrected") for r in controls)
    assert {r[1] for r in rows} == {"R1", "R5"} and len(R1_ROWS) == 12 and len(R5_ROWS) == 2
    known = set(sv._known_runs(ps))
    assert not [h for h in R1_HOUSES if tuple(sv._tokens(ps, h)) in known]
