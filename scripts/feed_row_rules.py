"""RDR-SMALL: four small rules of the nightly reader. Functions only: no request, no log, no switch.

- market_code: the two-letter code of a market that the catalogue writes with three letters.
- second_page: whether a page's handle names a shop's second page of a product, for its staff.
- shop_codes: the barcodes of a shop that keeps them in its SKU field.
- one_size: the size of a title that names exactly one bottle.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Callable, Dict, Optional, Set, Tuple

MARKET_CODES = {"UAE": "AE", "KSA": "SA"}


def market_code(value: Any) -> Any:
    """``value`` with "UAE" as "AE" and "KSA" as "SA"; any other value as it is."""
    return MARKET_CODES.get(value, value) if isinstance(value, str) else value


_SECOND_PAGE = re.compile(r"(?:\A|-)employees?(?:-\d+)?\Z")


def second_page(handle: Any) -> bool:
    """True when the last word of a Shopify handle is employee or employees, also with a number after it."""
    return isinstance(handle, str) and _SECOND_PAGE.search(handle) is not None


#: a shop's SKU field holds barcodes when it has this many 12 or 13 digit numbers ...
CODES_NEEDED = 20
#: ... and this many in a hundred of them end in the right check digit
CODES_SHARE = 90
CODE_COUNTS = ("numbers", "valid", "given", "two_skus", "two_sizes", "refused_range")
_NUMBER = re.compile(r"[0-9]{12,13}")
#: the 13-digit form's ranges for use inside a shop, for refunds and for coupons
_REFUSED_RANGE = re.compile(r"0[245]|2|9[89]|0{13}")


def shop_codes(
    skus: Dict[str, Set[Optional[str]]], valid: Callable[[str], bool]
) -> Tuple[Dict[str, str], Dict[str, int]]:
    """(size id -> barcode, the counts of CODE_COUNTS) for one shop.

    ``skus`` holds, for each size id, every SKU that the shop's pages gave it (None for a page
    without one); ``valid`` tests the check digit. A size with two SKUs gets no code, and a code
    on two sizes goes to neither."""
    counts = dict.fromkeys(CODE_COUNTS, 0)
    numbers = {
        sku
        for found in skus.values()
        for sku in found
        if sku and _NUMBER.fullmatch(sku)
    }
    good = {sku for sku in numbers if valid(sku)}
    counts["numbers"], counts["valid"] = len(numbers), len(good)
    if len(numbers) < CODES_NEEDED or 100 * len(good) < CODES_SHARE * len(numbers):
        return {}, counts
    sizes = Counter(
        code
        for found in skus.values()
        for code in {sku.zfill(13) for sku in found & good}
    )
    codes: Dict[str, str] = {}
    for size, found in skus.items():
        if not found & good:
            continue
        sku = next(iter(found))
        if len(found) > 1:
            counts["two_skus"] += 1
        elif _REFUSED_RANGE.match(sku.zfill(13)):
            counts["refused_range"] += 1
        elif sizes[sku.zfill(13)] > 1:
            counts["two_sizes"] += 1
        else:
            codes[size] = sku
    counts["given"] = len(codes)
    return codes, counts


TEXT_CUT = 500
#: Arabic and Persian digits, the Arabic decimal sign, the multiplication sign and the Cyrillic letter like x
_PLAIN = str.maketrans(
    "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"
    "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9\u066b\u00d7\u0445",
    "01234567890123456789.xx",
)
#: the Arabic stretch sign and vowel marks
_MARKS = re.compile("[\u0640\u064b-\u0652]")
_ML = (
    r"(?:ml|m\.l\.?|mil+ilit(?:er|re)s?|\u0645\u0644\u0644\u064a|\u0645\u0644\u064a|\u0645\u0644\u0644|\u0645\u0644)"
    r"(?![a-z\u0621-\u064a])"
)
_OZ = r"(?:fl\.? ?)?oz\b"
_UNIT = "(?:" + _ML + "|" + _OZ + ")"
_AMOUNT = r"(?<!\d)(?<!\d[.,])(\d{1,4}(?:[.,]\d{1,2})?|[.,]\d{1,2})\)? ?-? ?"
_IN_ML, _IN_OZ = re.compile(_AMOUNT + _ML), re.compile(_AMOUNT + _OZ)
_N = r"(?:[2-9]|[1-9]\d)"
_PIECES = (
    r"(?:pcs?|pieces?|packs?|pk|units|bottles|vials|perfumes|parfums|fragrances|scents|miniatures|minis"
    r"|\u0642\u0637\u0639|\u062d\u0628\u0627\u062a|\u0639\u0637\u0648\u0631|\u0639\u0628\u0648\u0627\u062a"
    r"|\u0639\u0644\u0628|\u0632\u062c\u0627\u062c\u0627\u062a)"
)
_SEVERAL = re.compile(
    "|".join(
        [
            # a set or several bottles, in words
            r"(?:\b|gift)sets?\b|\bg/s\b|\bcoffret|\bkit\b|\b(?:duo|trio|combo|dozen|bundle|each)\b",
            r"\btwin pack|\bbuy \d|\blot de \w|\b(?:box|case|pack|lot) of \w",
            r"\u0637\u0642\u0645|\u0645\u062c\u0645\u0648\u0639\u0629|\u062f\u0631\u0632\u0646|\u062f\u0632\u064a\u0646\u0629",
            r"\u062d\u0628\u062a\u064a\u0646|\u0642\u0637\u0639\u062a\u064a\u0646|\u0639\u0628\u0648\u062a\u064a\u0646"
            r"|\u0632\u062c\u0627\u062c\u062a\u064a\u0646|\u0639\u0637\u0631\u064a\u0646",
            r"\u0639\u062f\u062f ?" + _N + r"|\u0627\u0634\u062a\u0631\u064a",
            # a number of pieces: 3 pcs, 3 x 10ml, 10ml x 3, x3
            r"(?<![\w.])" + _N + " ?-? ?" + _PIECES + r"\b",
            r"(?<![\w.])" + _N + r" ?[x*] ?[^+]{0,40}?\d ?" + _UNIT,
            _UNIT + r"[) (]*(?:ed[ptc] )?[x*] ?" + _N + r"\b",
            r"\bx ?" + _N + r"\b(?! ?" + _UNIT + ")",
            # something added: a plus before a word or a number, or a second size after "and" or "with"
            r"\+ ?\(?\w",
            _UNIT
            + r"\)? ?(?:ed[ptc] )?(?:&|and\b|with\b|\u0648(?= )) ?.{0,80}?\d ?"
            + _UNIT,
        ]
    )
)
#: a choice whose unit is written once: 50/100ml, 50 or 100 ml, 2, 5, 10 ml
_CHOICE = re.compile(
    r"(?<![\w.,])\d{1,3}(?: ?(?:/|&|\bor\b|\band\b|\bto\b|\bou\b|\u0623\u0648|\u0627\u0648|\u0648) ?"
    r"|-|(?:, ?\d{1,3})+, ?)\d{1,3} ?" + _UNIT
)


def _number(match: "re.Match[str]") -> float:
    return float("0" + match.group(1).replace(",", "."))


def one_size(text: Any) -> Tuple[Optional[int], str]:
    """(size in ml, "one") when ``text`` names exactly one bottle, else (None, the reason).

    The reasons: several (a set, a pack, something added; asked first, so also where no size stands);
    no_size; many (two sizes or a choice); decimal (a size that is no whole number). Ounces count only where no ml stands, as
    price_service.extract_size_ml_any reads them. The first TEXT_CUT characters are read.
    """
    from app.services import kb_text_clean
    from app.services import price_service as ps

    if not isinstance(text, str):
        return None, "no_size"
    plain = _MARKS.sub("", kb_text_clean.key_text(text[:TEXT_CUT])).translate(_PLAIN)
    if _SEVERAL.search(plain):
        return None, "several"
    sizes = {_number(m) for m in _IN_ML.finditer(plain)}
    if not sizes:
        sizes = {
            ps.extract_size_ml_any("%s oz" % _number(m)) for m in _IN_OZ.finditer(plain)
        }
    if not sizes:
        return None, "no_size"
    if len(sizes) > 1 or _CHOICE.search(plain):
        return None, "many"
    size = sizes.pop()
    return (int(size), "one") if size == int(size) else (None, "decimal")
