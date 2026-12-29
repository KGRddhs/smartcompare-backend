"""RDR-SMALL and OPTION-WORD: five rules of the nightly reader. No request, no log, no settings read.

- market_code: the two-letter code of a market that the catalogue writes with three letters.
- second_page: whether a page's handle names a shop's second page of a product, for its staff.
- shop_codes: the barcodes of a shop that keeps them in its SKU field.
- one_size: the size of a title that names exactly one bottle.
- newest_readings: stored price rows without those that a rule's new row has replaced.
- option_kinds: what an option says besides a plain bottle: a tester, a sample, a refill, a set ...
- RowRules: the five for one shop's walk, each off, dry (it counts) or apply (it changes rows).
- front_mark: no rule but a word for the log: whether a page is a shop's own closed front.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

#: the five rules, each with its switch, which scripts.kb_seed_common.run_mode reads as off, dry or apply
FLAGS = {
    "market": "ENABLE_FEED_WALKER_MARKET_ISO",
    "second_page": "ENABLE_FEED_WALKER_SECOND_PAGE",
    "codes": "ENABLE_FEED_WALKER_SKU_GTIN",
    "size": "ENABLE_FEED_WALKER_SIZE_RULE",
    "option": "ENABLE_FEED_WALKER_OPTION_WORD",
}
ALL_OFF = dict.fromkeys(FLAGS, "off")

MARKET_CODES = {"UAE": "AE", "KSA": "SA"}


def market_code(value: Any) -> Any:
    """``value`` with "UAE" as "AE" and "KSA" as "SA"; any other value as it is."""
    return MARKET_CODES.get(value, value) if isinstance(value, str) else value


#: the one meta tag that a WooCommerce shop's own "coming soon" page carries in its head
_FRONT_NAME = r"""name\s*=\s*(?:"woo-coming-soon-page"|'woo-coming-soon-page')"""
_FRONT_YES = r"""content\s*=\s*(?:"yes"|'yes')"""
_FRONT_MARK = re.compile(
    rf"<meta\s+(?:{_FRONT_NAME}\s+{_FRONT_YES}|{_FRONT_YES}\s+{_FRONT_NAME})\s*/?>",
    re.I | re.A,
)
#: what front_mark stops at, in the order of the page; a meta tag is taken whole, and a
#: quotation mark opens a value only behind an equals sign, as for a browser
_HEAD_STEP = re.compile(
    r"</head(?=[\s/>])|<body(?=[\s/>])|<!--|<(?:script|style|title)(?=[\s/>])"
    r"|<meta(?=[\s/])"
    r"""(?:[^>=]++|=\s*+(?:"[^"]*+(?:"|\Z)|'[^']*+(?:'|\Z))?+)*+>?""",
    re.I | re.A,
)
_HEAD_CLOSE = {
    "<!--": re.compile("-->"),
    "<script": re.compile(r"</script(?=[\s/>])", re.I | re.A),
    "<style": re.compile(r"</style(?=[\s/>])", re.I | re.A),
    "<title": re.compile(r"</title(?=[\s/>])", re.I | re.A),
}


def front_mark(body: Any) -> bool:
    """Whether the head of a page carries that tag, both orders, both quotation marks, any
    case; never in the body, a comment, a script, a style or the title. False says "not
    seen", never "open". One forward pass: whatever is opened and never closed ends the
    look, and so does a page without the end of its head."""
    text, at, seen = body if isinstance(body, str) else "", 0, False
    while (step := _HEAD_STEP.search(text, at)) is not None:
        word, at = step.group(), step.end()
        if word.lower() in ("</head", "<body"):
            return seen
        if word[:5].lower() == "<meta":
            if not word.endswith(">"):
                return False
            seen = seen or _FRONT_MARK.fullmatch(word) is not None
            continue
        close = _HEAD_CLOSE[word.lower()].search(text, at - 2)  # "<!-->" closes itself
        if close is None:
            return False
        at = close.end()
    return False


_SECOND_PAGE = re.compile(r"(?:\A|(?<!-for)-)employees?(?:-\d+)?\Z")


def second_page(handle: Any) -> bool:
    """True when the last word of a Shopify handle is employee or employees, also with a number after it,
    but not after "for": gifts-for-employees is a page for customers."""
    return isinstance(handle, str) and _SECOND_PAGE.search(handle) is not None


#: a shop's SKU field holds barcodes when it has this many 12 or 13 digit numbers ...
CODES_NEEDED = 20
#: ... and this many in a hundred of them end in the right check digit; the numbers of one length
#: count only when this many in a hundred of that length do
CODES_SHARE, LENGTH_SHARE = 90, 80
CODE_COUNTS = (
    "sku_numbers",
    "sku_valid",
    "codes_found",
    "codes_two_skus",
    "codes_two_sizes",
    "codes_refused_range",
    "codes_of_sets",
)
_NUMBER = re.compile(r"[0-9]{12,13}")
#: the 13-digit form's ranges for use inside a shop, for refunds and for coupons, and a short
#: number of a till that was filled up with noughts
_REFUSED_RANGE = re.compile(r"0[245]|2|9[89]|0{5}")


def shop_codes(
    skus: Dict[str, Set[Optional[str]]],
    valid: Callable[[str], bool],
    taken: Sequence[str] = (),
) -> Tuple[Dict[str, str], Dict[str, int]]:
    """(size id -> barcode, the counts of CODE_COUNTS) for one shop.

    ``skus`` holds, for each size id, every SKU that the shop's pages gave it (None for a page
    without one); ``valid`` tests the check digit; ``taken`` holds the barcodes that sizes have
    already. A size with two SKUs gets no code, and a code on two sizes goes to neither.
    """
    counts = dict.fromkeys(CODE_COUNTS, 0)
    numbers = {
        sku
        for found in skus.values()
        for sku in found
        if sku and _NUMBER.fullmatch(sku)
    }
    good = {sku for sku in numbers if valid(sku)}
    counts["sku_numbers"], counts["sku_valid"] = len(numbers), len(good)
    if len(numbers) < CODES_NEEDED or 100 * len(good) < CODES_SHARE * len(numbers):
        return {}, counts
    for length in (12, 13):
        same = {sku for sku in numbers if len(sku) == length}
        if 100 * len(same & good) < LENGTH_SHARE * len(same):
            good -= same
    sizes = Counter(
        code
        for found in skus.values()
        for code in {sku.zfill(13) for sku in found & good}
    )
    sizes.update(code.zfill(13) for code in taken)
    codes: Dict[str, str] = {}
    for size, found in skus.items():
        if not found & good:
            continue
        sku = next(iter(found))
        if len(found) > 1:
            counts["codes_two_skus"] += 1
        elif _REFUSED_RANGE.match(sku.zfill(13)):
            counts["codes_refused_range"] += 1
        elif sizes[sku.zfill(13)] > 1:
            counts["codes_two_sizes"] += 1
        else:
            codes[size] = sku
    counts["codes_found"] = len(codes)
    return codes, counts


TEXT_CUT = 500
#: the largest size in ml that a row can hold (ML_MAX of the reader)
LARGEST = 5000
#: Arabic and Persian digits, the Arabic decimal sign, the multiplication sign and the Cyrillic letter like x
_PLAIN = str.maketrans(
    "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"
    "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9\u066b\u00d7\u0445",
    "01234567890123456789.xx",
)
#: the Arabic stretch sign and vowel marks
_MARKS = re.compile("[\u0640\u064b-\u0652]")
_ML = (
    r"(?:mls?|m\.l\.?|mil+ilit(?:er|re)s?|\u0645\u0644\u0644\u064a|\u0645\u0644\u064a|\u0645\u0644\u0644|\u0645\u0644)"
    r"(?![a-z\u0621-\u064a])"
)
_OZ = r"(?:fl\.? ?)?oz\b"
_UNIT = "(?:" + _ML + "|" + _OZ + ")"
_AMOUNT = r"(?<![\d\u2044])(?<!\d[.,])(\d{1,4}(?:[.,]\d{1,2})?|%s[.,]\d{1,2})\)? ?-? ?"
#: "EDP.50ml" is 50 ml: a point right behind a letter is no decimal point; "Spray.5 oz" is half an ounce
_IN_ML = re.compile(_AMOUNT % r"(?<![^\W\d_])" + _ML)
_IN_OZ = re.compile(_AMOUNT % "" + _OZ)
_N = r"(?:[2-9]|[1-9]\d)"
_PIECES = (
    r"(?:pcs?|pieces?|packs?|pk|units|bottles|vials|perfumes|parfums|fragrances|scents|miniatures|minis"
    r"|\u0642\u0637\u0639[\u0629\u0647]?|\u062d\u0628(?:\u0627\u062a|[\u0629\u0647])|\u0639\u0637\u0648\u0631|\u0639\u0628\u0648\u0627\u062a"
    r"|\u0639\u0644\u0628|\u0632\u062c\u0627\u062c\u0627\u062a)"
)
_SEVERAL = re.compile(
    "|".join(
        [
            # a set or several bottles, in words
            r"(?:\b|gift)sets?\b|\bg/s\b|\bcoffret|\bkit\b|\b(?:duo|trio|combo|dozen|bundle|each)\b",
            r"\b(?:twin|double|triple|multi)[ -]?pack|\bbogo\b|\bbuy[ -]?(?:\d|one\b|two\b)",
            r"\blot de \w|\b(?:box|carton|case|pack|lot) of (?!1\b|one\b)\w",
            r"\u0637\u0642\u0645|(?<!\u0645\u0646 )\u0645\u062c\u0645\u0648\u0639[\u0629\u0647]|\u062f\u0631\u0632\u0646|\u062f\u0631?\u0632\u064a\u0646[\u0629\u0647]"
            r"|\u0628\u0643\u062c|\u0628\u0627\u0643\u062c|\b\u0633\u064a\u062a\b",
            r"\u062d\u0628\u062a\u064a\u0646|\u0642\u0637\u0639\u062a\u064a\u0646|\u0639\u0628\u0648\u062a\u064a\u0646"
            r"|\u0632\u062c\u0627\u062c\u062a\u064a\u0646|\u0639\u0637\u0631\u064a\u0646|\u0639\u0644\u0628\u062a\u064a\u0646",
            r"\u0639\u062f\u062f ?" + _N + r"|[\u0627\u0625]\u0634\u062a\u0631",
            # a number of pieces: 3 pcs, 3 x 10ml, 10ml x 3, x3
            r"(?<![\w.])" + _N + " ?-? ?" + _PIECES + r"\b",
            r"(?<![\w.])" + _N + r" ?[x*] ?.{0,40}?\d ?" + _UNIT,
            _UNIT + r"[) (]*(?:ed[ptc] )?[x*] ?" + _N + r"\b",
            r"\bx ?" + _N + r"\b(?! ?" + _UNIT + ")",
        ]
    )
)
#: lotion, cream, gel, shampoo, scented cream
_SECOND = r"(?:\u0644\u0648\u0634\u0646|\u0643\u0631\u064a\u0645|\u062c\u0644|\u0634\u0627\u0645\u0628\u0648|\u0645\u062e\u0645\u0631\u064a[\u0629\u0647])\b"
#: the Arabic "and" is written on its word: it is read before a blank, before "perfume" and before these words
_AND = (
    r"\)? ?(?:ed[ptc] )?(?:&|and\b|with\b|plus\b|\u0645\u0639\b|\u0648(?= |\u0639\u0637\u0631|"
    + _SECOND
    + ")) ?"
)
_ADDED = re.compile(
    "|".join(
        [
            # a plus before a word or a number
            r"\+ ?\(?\w",
            # a second product: with body lotion, 100ml & deodorant
            r"\bwith (?:\w+[ -]){0,3}?(?:lotion|gel|deo\w*|mist|cream|shampoo)\b",
            _UNIT
            + _AND
            + r"(?:\w+[ -]){0,3}?(?:(?:lotion|gel|deo\w*|mist|cream|shampoo|candle|oil)\b|"
            + _SECOND
            + ")",
            # a second size
            _UNIT + _AND + r".{0,80}?\d ?" + _UNIT,
        ]
    )
)
#: a choice whose unit is written once: 50/100ml, 50 or 100 ml, 2, 5, 10 ml
_FIRST = (
    r"(?<![\w.,])\d{1,3}(?: ?(?:/|&|\bor\b|\band\b|\bto\b|\bou\b|\u0623\u0648|\u0627\u0648|\u0648) ?"
    r"|-|(?:, ?\d{1,3}){1,8}, ?)\d{1,3} ?"
)
_CHOICE, _CHOICE_OZ = re.compile(_FIRST + _ML), re.compile(_FIRST + _OZ)


def _number(match: "re.Match[str]") -> float:
    return float("0" + match.group(1).replace(",", "."))


def _plain_text(text: str) -> str:
    """The first TEXT_CUT characters in small letters and Western digits, without marks."""
    from app.services import kb_text_clean

    return _MARKS.sub("", kb_text_clean.key_text(text[:TEXT_CUT])).translate(_PLAIN)


def one_size(text: Any) -> Tuple[Optional[int], str]:
    """(size in ml, "one") when ``text`` names exactly one bottle, else (None, the reason).

    The reasons: several (a set or a pack) and added (a second product or a second size beside the
    first), both asked first, so also where no size stands; no_size; many (two sizes or a choice);
    odd (no whole number, or above LARGEST). Ounces count only where no ml stands, as
    price_service.extract_size_ml_any reads them: "15ml (1/2 oz)" is one size. The first TEXT_CUT
    characters are read.
    """
    from app.services import price_service as ps

    if not isinstance(text, str):
        return None, "no_size"
    plain = _plain_text(text)
    if _SEVERAL.search(plain):
        return None, "several"
    if _ADDED.search(plain):
        return None, "added"
    sizes, choice = {_number(m) for m in _IN_ML.finditer(plain)} - {0}, _CHOICE
    if not sizes:
        ounces = {_number(m) for m in _IN_OZ.finditer(plain)} - {0}
        sizes = {ps.extract_size_ml_any("%s oz" % ounce) for ounce in ounces}
        choice = _CHOICE_OZ
    if not sizes:
        return None, "no_size"
    if len(sizes) > 1 or choice.search(plain):
        return None, "many"
    size = sizes.pop()
    if size != int(size) or size > LARGEST:
        return None, "odd"
    return int(size), "one"


#: what an option's own title says when it is not the page's plain bottle, in the order of the counts
KINDS = ("tester", "sample", "refill", "set", "sizes", "care", "flawed")


def _word(latin: str, arabic: str) -> "re.Pattern[str]":
    """One of these as a whole word, also right behind the "ml" of a size; an Arabic one also behind
    "and", "the", "for" and "with", which are written on it."""
    return re.compile(
        rf"(?:(?<![a-z])|(?<=ml))(?:{latin})(?![a-z])"
        rf"|(?:(?<![\u0621-\u064a])|(?<=[0-9]\u0645\u0644))\u0648?(?:\u0628?\u0627\u0644|\u0644\u0644|[\u0628\u0644])?(?:{arabic})(?![\u0621-\u064a])"
    )


#: the words of each kind; a set is also what one_size calls several or added, and an option that names
#: more than one size is of the kind sizes, which has no words
_KIND_WORDS = {
    "tester": _word(
        r"test(?:er|eur)s?|tstr",
        r"\u062a[\u064a\u0627]?\u0633\u062a\u064a?\u0631(?:\u0627\u062a|\u0632)?",
    ),
    "sample": _word(
        r"samples?|decant(?:s|ed)?|vials?|[e\u00e9]chantillons?",
        r"\u0639\u064a\u0646(?:[\u0629\u0647]|\u0627\u062a)|\u062a\u0642\u0633\u064a\u0645(?:[\u0629\u0647]|\u0627\u062a)?|\u062f\u064a\u0643\u0627?\u0646\u062a"
        r"|\u0633\u0627?\u0645\u0628\u0644|\u062a\u062c\u0631\u064a\u0628\u064a[\u0629\u0647]?|\u062a\u062c\u0631\u0628[\u0629\u0647]",
    ),
    "refill": _word(
        r"re-?fills?(?!-able| not included| sold separately)|refil|recharges?(?! non)",
        r"\u0631\u064a?\u0641\u064a?\u0644|[\u0627\u0623\u0625]\u0639\u0627\u062f[\u0629\u0647] (?:\u0627\u0644|\u0644\u0644)?\u062a\u0639\u0628\u0626[\u0629\u0647]",
    ),
    "set": _word(
        r"(?<!with )gift[ -]?packs?|hampers?|(?<=ml )w/ ?[0-9]+ ?ml"
        r"|\A\W*(?:[2-9]|1[0-2]) ?(?:bottle|piece)",
        r"\A\W*(?:[2-9]|1[0-2]) ?(?:\u0639\u0637\u0631|\u0639\u0644\u0628[\u0629\u0647]|\u0632\u062c\u0627\u062c[\u0629\u0647]|\u0639\u0628\u0648[\u0629\u0647])|\u0628\u0627\u0642[\u0629\u0647]|\u0628\u0627?\u0643\u064a?\u062c(?:\u0627\u062a)?(?! (?:\u0627\u0644)?\u062c\u062f\u064a\u062f)|\u062d\u0628\u062a\u0627\u0646",
    ),
    "care": _word(
        r"(?:hair|body|beard|shower|bath|hand|face|room|linen|fabric|car|home|pillow|clothes)[ -]?"
        r"(?:(?:&|and) ?(?:body|hair) ?)?"
        r"(?:mists?|sprays?|perfumes?|parfums?|fragrances?|lotions?|creams?|gels?|wash|oils?|butters?|milks?"
        r"|scrubs?|powders?|fresheners?|splash(?:es)?)"
        r"|(?<!fine[ -])mists?|lotions?|d[e\u00e9]o(?:s|dorants?)?|anti[ -]?perspirants?|after[ -]?shaves?|shampoos?"
        r"|conditioners?|soaps?|candles?|diffusers?|fresheners?|savons?|bougies?|gel douche"
        r"|hair[ -](?:ed[ptc]|parfume|perfum)|for (?:the |your )?hair|cheveux",
        r"\u0644\u0648\u0634\u0646|\u0634\u0627\u0645\u0628\u0648|\u0635\u0627\u0628\u0648\u0646[\u0629\u0647]?|\u0634\u0645\u0639[\u0629\u0647]|\u0634\u0645\u0648\u0639|\u063a\u0633\u0648\u0644"
        r"|\u0641\u0648\u0627\u062d[\u0629\u0647]|\u0645\u0632\u064a\u0644 (?:\u0627\u0644)?\u062a?\u0639\u0631\u0642|\u062f\u064a\u0648\u062f\u0631\u0627?\u0646\u062a"
        r"|\u062f\u064a\u0648\u062f\u0648\u0631\u0627?\u0646\u062a|\u0634\u0627?\u0648\u0631 \u062c\u064a?\u0644|\u062c\u0644 (?:\u0627\u0644)?\u0627\u0633\u062a\u062d\u0645\u0627\u0645"
        r"|\u0645\u064a?\u0633\u062a|\u0628\u0648\u062f\u064a \u0633\u0628\u0631\u0627\u064a|\u0645\u062e\u0645\u0631\u064a[\u0629\u0647]|\u0628\u0639\u062f (?:\u0627\u0644)?\u062d\u0644\u0627\u0642[\u0629\u0647]"
        r"|(?:\u0639\u0637\u0631|\u0645\u0639\u0637\u0631|\u0628\u062e\u0627\u062e|\u0633\u0628\u0631\u0627\u064a|\u0632\u064a\u062a|\u0643\u0631\u064a\u0645|\u0631\u0630\u0627\u0630"
        r"|\u0645\u0631\u0637\u0628|\u0628[\u0627\u064a]?\u0631\u0641\u064a\u0648\u0645) (?:\u0627\u0644|\u0644\u0644)?(?:\u0634\u0639\u0631|\u062c\u0633\u0645|\u062c\u0648|\u0633\u064a\u0627\u0631[\u0629\u0647]|\u0645\u0641\u0627\u0631\u0634|\u0645\u0644\u0627\u0628\u0633"
        r"|\u063a\u0631\u0641[\u0629\u0647]?|\u0645\u0646\u0632\u0644)",
    ),
    "flawed": _word(
        r"un-?boxed|boxless|(?:no|with ?out|w/o(?:ut)?|missing|sans)[ -]"
        r"(?:(?:the|its|an?|outer|original) ){0,2}(?:box|cap|lid|packaging|carton|bo[i\u00ee]te)(?! cadeau)"
        r"|(?<!gift )(?<!wooden )(?<!extra )(?:box|cap) (?:missing|open|not included)|open(?:ed)?[ -]box|opened|unsealed"
        r"|pre-?owned|damaged?|dented|used|scratch(?:ed|es)?|defect(?:s|ive)?",
        r"(?:\u0628\u062f\u0648\u0646|\u0628\u0644\u0627|\u062f\u0648\u0646|\u0645\u0646 \u063a\u064a\u0631) (?:\u0627\u0644)?"
        r"(?:\u0639\u0644\u0628[\u0629\u0647]|\u0643\u0631\u062a\u0648\u0646[\u0629\u0647]?|\u0628\u0648\u0643\u0633|\u063a\u0637\u0627\u0621?|\u0635\u0646\u062f\u0648\u0642|\u063a\u0644\u0627\u0641)"
        r"(?! (?:\u0627\u0644)?(?:\u0647\u062f|[\u0627\u0625]\u0647\u062f\u0627|\u062e\u0634\u0628|\u0641\u0627\u062e\u0631))"
        r"|\u0645\u0641\u062a\u0648\u062d[\u0629\u0647]?|\u0645\u0633\u062a\u0639\u0645\u0644[\u0629\u0647]?"
        r"|\u0645\u0633\u062a\u062e\u062f\u0645[\u0629\u0647]?|\u062a\u0627\u0644\u0641[\u0629\u0647]?|\u0645\u062a\u0636\u0631\u0631[\u0629\u0647]?"
        r"|\u0645\u0643\u0633\u0648\u0631[\u0629\u0647]?",
    ),
}
#: right in front of a word: the option is not so ("no tester", "never used"), or the bottle can be
#: filled again
_NOT = re.compile(
    r"(?:(?<![a-z])(?:(?:no|non|not|never|without|w/o|sans)[ -]|un-)(?:an? |any |the |free |been )?"
    r"|(?<![\u0621-\u064a])\u0648?(?:\u0627\u0644)?(?:\u063a\u064a\u0631|\u0644\u064a\u0633[\u062a\u0629]?|\u0628\u062f\u0648\u0646|\u0628\u0644\u0627|\u062f\u0648\u0646|\u0645\u0648|\u0645\u0628|\u0645\u0634"
    r"|\u0642\u0627\u0628\u0644[\u0629\u0647]?|\u064a\u0645\u0643\u0646|[\u0627\u0625]\u0645\u0643\u0627\u0646\u064a[\u0629\u0647]) )\Z"
)
#: what can stand in the text of ONE bottle behind a plus or a "with", also a sample when no size is
#: named for it, and "not a set"
_STILL_ONE = re.compile(
    r"(?:\+|&|(?<![a-z])(?:with|and|plus)) ?(?:(?:an?|the|its|free|gift|original|home|express) )*"
    r"(?:(?:box|carton|cap|bag|pouch|wrap(?:ping)?|shipping|delivery)(?![a-z]| of)|samples?(?![a-z]| ?\(?[0-9])"
    r"|(?<=free )gift(?![a-z]| ?set))"
    r"|(?<=ml )\(?free samples?(?! ?\(?[0-9])"
    r"|\+ ?[0-9.,]+ ?(?:bh?d|aed|dhs?|sa?r|qa?r|kw?d|omr|usd)(?![a-z])"
    r"|\+ ?[0-9.,]+ ?(?:\u062f\.?\u0628|\u062f\u064a\u0646\u0627\u0631|\u0631\u064a\u0627\u0644|\u062f\u0631\u0647\u0645)"
    r"|(?:\+ ?|\u0645\u0639 )(?:\u0627\u0644)?(?:\u0639\u0644\u0628[\u0629\u0647]|\u0628\u0648\u0643\u0633|\u0643\u0631\u062a\u0648\u0646[\u0629\u0647]?|\u0643\u064a\u0633|\u063a\u0637\u0627\u0621?|\u062a\u063a\u0644\u064a\u0641"
    r"|\u062a\u0648\u0635\u064a\u0644|\u0634\u062d\u0646|\u0647\u062f\u064a[\u0629\u0647](?= \u0645\u062c\u0627\u0646)|\u0639\u064a\u0646(?:[\u0629\u0647]|\u0627\u062a)(?! ?\(?[0-9]))(?: \u0647\u062f(?:\u064a[\u0629\u0647]|\u0627\u064a\u0627))?(?: \u0645\u062c\u0627\u0646\u064a[\u0629\u0647]?)?(?![\u0621-\u064a])"
    r"|(?<![a-z])(?:no|non|not)[ -](?:a )?(?:gift )?set"
)
#: ... of these the extras: beside the plain bottle of its size an option with one of them goes
_EXTRA = re.compile(
    r"sample|bag|pouch|wrap|shipping|delivery|free gift\Z|[0-9]|\u0634\u062d\u0646|\u0647\u062f\u064a[\u0629\u0647] \u0645\u062c\u0627\u0646|\u0639\u064a\u0646|\u0643\u064a\u0633|\u062a\u063a\u0644\u064a\u0641|\u062a\u0648\u0635\u064a\u0644"
)
#: the words of a plain option: its size and what tells nothing ...
_PLAIN_OPTION = _word(
    r"size|bottle|spray|natural|vapo(?:risateur)?|de|du|la|le|perfume|fragrance|for|pour"
    r"|default|title|new|sealed|original|authentic|genuine|brand|bnib|retail|full|regular|standard"
    r"|boxed|and|the|(?:non[ -])?refillable|one|single|piece|pc"
    r"|unit|[ld](?=['\u2019])",
    r"\u0639\u0637\u0631|\u0648|\u0628\u062e\u0627\u062e|\u062d\u062c\u0645|\u062c\u062f\u064a\u062f[\u0629\u0647]?|[\u0627\u0623]\u0635\u0644\u064a[\u0629\u0647]?|\u0645\u062e\u062a\u0648\u0645[\u0629\u0647]?|\u0645\u063a\u0644\u0641[\u0629\u0647]?|\u0643\u0627\u0645\u0644[\u0629\u0647]?"
    r"|\u0632\u062c\u0627\u062c[\u0629\u0647]|\u0639\u0628\u0648[\u0629\u0647]|\u062d\u0628[\u0629\u0647]|\u0648\u0627\u062d\u062f[\u0629\u0647]?",
)
#: ... with its box and cap, when it says "with" or "in": alone they can be what is sold ...
_PACKED = _word(
    r"(?:(?:with|w/?|in|and|&|\+) ?(?:(?:the|its|an?|new|original|retail|sealed|full) )*"
    r"(?:cap|box|carton|packaging)|(?:(?:original|retail) packaging|(?:original|retail|sealed) box)(?! ?(?:[&+]|and |with )))",
    r"(?:\u0645\u0639 |\u0628|\u0648 ?|\+ ?)(?:\u0627\u0644)?(?:\u0639\u0644\u0628[\u0629\u0647]|\u0643\u0631\u062a\u0648\u0646[\u0629\u0647]?|\u0628\u0648\u0643\u0633|\u063a\u0637\u0627\u0621?)",
)
#: ... what it is without ...
_WITHOUT = _word(
    r"(?:non|not|no|without)[ -](?:a )?testers?"
    r"|(?:no|without) (?:(?:a|free|gift) )*(?:bag|pouch|wrap(?:ping)?|samples?)(?! ?(?:[&,/+]|and ))",
    r"(?:\u063a\u064a\u0631|\u0628\u062f\u0648\u0646) (?:\u062a\u0633\u062a\u0631|(?:\u0639\u064a\u0646[\u0629\u0647]|\u0643\u064a\u0633|\u062a\u063a\u0644\u064a\u0641)(?: \u0647\u062f\u064a[\u0629\u0647])?(?! ?[\u0648&,\u060c/+]))",
)
#: "eau de" in front of a strength
_EAU = r"eau[ ._-]?(?:d[eu]?['\u2019 ._-]?)?"
#: ... its strength ...
_STRENGTHS = {
    "edp": _word(
        r"e[. -]{0,2}d[. -]{0,2}p|" + _EAU + r"p[ae]rf[uü]?me?s?",
        r"[\u0627\u0623]\u0648 ?\u062f[\u0648\u064a\u0649] ?\u0628[\u0627\u064a]?\u0631\u0641(?:\u064a\u0648\u0645|\u0648\u0645|\u064a\u0645|\u0627\u0646|\u0627\u0645)|\u0645\u0627\u0621 (?:\u0627\u0644)?\u0639\u0637\u0631|[\u0627\u0623\u0625]\u064a ?\u062f\u064a ?\u0628\u064a",
    ),
    "edt": _word(
        r"e[. -]{0,2}d[. -]{0,2}t|(?:" + _EAU + r")?toil+et+e?s?",
        r"(?:[\u0627\u0623]\u0648 ?\u062f[\u0648\u064a\u0649] ?|\u0645\u0627\u0621 (?:\u0627\u0644)?)?(?:\u062a\u0648\u0627?\u0644\u062a|\u062a\u0648[\u0627\u064a]?\u0644\u064a\u062a|\u062a\u0648[\u0627\u064a]\u0644\u064a\u0647)|[\u0627\u0623\u0625]\u064a ?\u062f\u064a ?\u062a\u064a",
    ),
    "edc": _word(
        r"e[. -]{0,2}d[. -]{0,2}c|" + _EAU + r"col(?:ogne|onge)",
        r"(?:[\u0627\u0623]\u0648 ?\u062f[\u0648\u064a\u0649] ?|\u0645\u0627\u0621 (?:\u0627\u0644)?)(?:\u0643\u0648\u0644\u0648\u0646(?:\u064a[\u0627\u0629\u0647])?|\u0643\u0644\u0648\u0646\u064a[\u0627\u0629\u0647])",
    ),
    "parfum": _word(
        r"extr(?:aits?|act)|pure p[ae]rfume?",
        r"[\u0627\u0625]\u0643\u0633\u062a\u0631\u064a[\u062a\u0647\u0629]",
    ),
}
#: ... and two more names of one, which in a page's title mostly mean any perfume
_ALONE = {
    "edp": _word(
        r"(?!)",
        r"\u0628[\u0627\u064a]?\u0631\u0641(?:\u064a\u0648\u0645|\u0648\u0645|\u064a\u0645|\u0627\u0646|\u0627\u0645)",
    ),
    "edc": _word(
        r"cologne|colonge",
        r"\u0643\u0648\u0644\u0648\u0646(?:\u064a[\u0627\u0629\u0647])?|\u0643\u0644\u0648\u0646\u064a[\u0627\u0629\u0647]",
    ),
    "parfum": _word(r"parfums?", r"(?!)"),
}
#: ... unless it stands in a house's name: at the title's start, or behind "by", a dash or a quotation mark
_HOUSE = re.compile(
    r"parfums"
    r"|(?:^|[-|:(\"\u2013\u2014\u201c\u00ab] ?|(?<![a-z])by )(?:le )?parfum d(?:(?:es?|u)(?![a-z])|(?=['\u2019]))"
)
_ARABIC_WORDS = re.compile("[\u0621-\u064a]+")
#: ... and for whom it is
_WHOM = {
    "men": _word(
        r"(?:gentle)?m[ae]n(?:['\u2019]?s)?|him|homme|males?|gents?|lui|uomo|(?<!/)m(?![./&-]| [a-z&])",
        r"\u0631\u062c\u0627\u0644|\u0631\u062c\u0627\u0644[\u064a\u0649][\u0629\u0647]?|\u0631\u062c\u0644",
    ),
    "women": _word(
        r"wom[ae]n(?:['\u2019]?s)?|lad(?:y|ies)|hers?|femme|females?|elle|donna"
        r"|(?<!/)[wf](?![./&-]| [a-z&])",
        r"\u0646\u0633\u0627\u0621|\u0646\u0633\u0627\u0626[\u064a\u0649][\u0629\u0647]?|\u0633\u064a\u062f\u0627\u062a|\u062d\u0631\u064a\u0645\u064a|\u0645\u0631[\u0627\u0623][\u0629\u0647]",
    ),
    "unisex": _word(r"unisex", r"\u062c\u0646\u0633\u064a\u0646"),
}
#: ... and words of a title that may say it
_MAY_BE = {
    "men": _word(
        r"boys?|mr|king",
        r"\u0634\u0628\u0627\u0628[\u064a\u0649]|\u0648\u0644\u0627\u062f[\u064a\u0649]",
    ),
    "women": _word(
        r"girls?|miss|mrs|queen",
        r"\u0633\u062a\u0627\u062a[\u064a\u0649]|\u0628\u0646\u0627\u062a[\u064a\u0649]",
    ),
    "kids": _word(
        r"kids?|child(?:ren)?|baby", r"[\u0627\u0623]\u0637\u0641\u0627\u0644"
    ),
}
#: more than one of something: a number of boxes, "one and one", a perfume and its spray, but not "new and
#: sealed"; and a thing for another one: a spray for the bottle
_MANY = re.compile(
    r"(?:&|(?<![a-z])and) ?(?:the )?(?:perfume|parfum|bottle|spray|one|[0-9])"
    r"|(?:^|"
    + _UNIT
    + r"(?:[^&]*\w)?(?<!new)(?<!sealed)(?<!original)(?<!authentic)(?<!genuine)(?<!full)"
    r"|(?<![a-z])(?:bottle|spray|size|perfume|parfum))[^\w&]*(?:&|(?<![a-z])and) ?"
    r"(?:(?:the|brand|new|single|regular|standard|natural|full|refillable)[ -])*"
    r"(?:perfume|parfum|bottle|spray|size|one|full|ed[ptc])(?![a-z])"
    r"|(?<![a-z])(?:for|pour) (?:the )?(?:perfume|bottle|spray)"
    r"|\u0644\u0644(?:\u0639\u0637\u0631|\u0632\u062c\u0627\u062c|\u0639\u0628\u0648)"
    r"|(?<![\u0621-\u064a])\u0648 ?(?:\u0627\u0644)?(?:\u0639\u0637\u0631|\u0628\u062e\u0627\u062e|\u0632\u062c\u0627\u062c|\u0639\u0628\u0648|\u062d\u0628[\u0629\u0647]|\u0648\u0627\u062d\u062f|\u0628[\u0627\u064a]?\u0631\u0641|\u062d\u062c\u0645|[0-9])"
)
#: a perfume, which on the page of a hair mist or a body lotion is another product
_SCENT = _word(r"perfume|fragrance", r"\u0639\u0637\u0631")
#: ... it and one more word of a plain bottle can tell two articles of one size apart
_TELLS = re.compile(_SCENT.pattern + "|refillable")
#: ... as it is on the page of an oil or of incense
_OIL = _word(
    r"(?:(?:perfume|fragrance)d? )?oils?|b[au]k?h+[ou]{1,2}r",
    r"\u062f\u0647\u0646|\u0632\u064a\u062a|\u0628\u062e\u0648\u0631",
)
#: known too, but no words of a plain bottle
_GIFT = _word(r"gift", r"\u0647\u062f\u064a[\u0629\u0647]")
_SET = _word(r"sets?|of|pcs|pieces?|coffrets?", r"\u0637\u0642\u0645")
#: what the box of a dozen is called too
_BOX = re.compile(
    r"box|carton|\u0639\u0644\u0628|\u0643\u0631\u062a\u0648\u0646|\u0628\u0648\u0643\u0633"
)
_ODD = re.compile(r"[^\W\d_]+|[%\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]")
#: "1 bottle", "1 x" and "x1" tell nothing; "Bottle 1" and "Size 1" do
_ONE = re.compile(
    r"(?<![0-9])1 ?(?:x|bottle|piece|pc|unit|perfume|\u062d\u0628[\u0629\u0647]|\u0632\u062c\u0627\u062c[\u0629\u0647]|\u0639\u0628\u0648[\u0629\u0647]|\u0639\u0637\u0631)"
    r"|x ?1"
)
#: a number and the size behind it: "No 5/100ml"
_JOINED = re.compile(
    r"((?<![a-z])(?:no\.?|number) ?|# ?|\u0631\u0642\u0645 ?)?(\d{1,3}) ?[/-] ?(?=\d[\d.]* ?"
    + _UNIT
    + ")"
)
#: two letters that a Persian keyboard writes in their own way
_PERSIAN = str.maketrans("\u06cc\u06a9", "\u064a\u0643")


@lru_cache(maxsize=4096)
def _option_text(text: str) -> str:
    return _plain_text(text).translate(_PERSIAN)


def _parts(text: str) -> str:
    """``text`` where the slash that Shopify puts between an option's parts is no choice of sizes."""
    return text.replace(" / ", " | ")


def option_kinds(text: str) -> Tuple[str, ...]:
    """What ``text`` says besides a plain bottle: the names of KINDS that it holds, in their order."""
    plain = _option_text(text)
    left, cut = _STILL_ONE.subn(" ", plain)
    said = set()
    for kind, words in _KIND_WORDS.items():
        read = left if kind == "sample" else plain  # 100ml with a free sample
        if any(not _NOT.search(read, 0, m.start()) for m in words.finditer(read)):
            said.add(kind)
    why = one_size(_parts(left))[1]
    if why in ("several", "added") or (cut and why == "many"):  # 100ml + pouch 10ml
        said.add("set")
    ml, oz = ({*map(_number, size.finditer(left))} - {0} for size in (_IN_ML, _IN_OZ))
    # 100ml + 10ml too, and 100ml / 0.33 oz, which the reader takes for 10
    if why == "many" or len(ml) > 1 or any(a > 45 * b for a in ml for b in oz):
        said.add("sizes")
    return tuple(kind for kind in KINDS if kind in said)


def _unjoined(text: str, title: str) -> str:
    """An option's text without the number in front of its size that stands in the title, or behind "No"."""
    names = _numbers(_CHOICE.sub(" ", _option_text(title)))
    return _JOINED.sub(
        lambda m: " " if m.group(1) or m.group(2) in names else m.group(),
        _option_text(text),
    )


def _misread(text: str, size: Optional[int], ours: bool) -> bool:
    """Whether an option gets a size that does not stand there: 5 or the title's from "7.5ml"; 125 from
    "3,4 oz", unless the size rule is at apply too (``ours``) and reads it."""
    own, why = one_size(_parts(_STILL_ONE.sub(" ", _option_text(text))))
    if size is None or own is None:
        return why == "odd"
    return not ours and abs(size - own) * 20 > size


def _says_else(text: str, title: str, *lists: "re.Pattern[str]") -> bool:
    """Whether an option holds a word of these lists that its page's title does not hold."""
    known, plain = set(_ODD.findall(_option_text(title))), _option_text(text)
    said = (m.group() for words in lists for m in words.finditer(plain))
    return any(not known.issuperset(_ODD.findall(words)) for words in said)


def _claims(text: str, title: bool = False) -> Tuple[Set[str], Set[str]]:
    """The strengths that a text names, and for whom it says that the bottle is: men, women, both or
    nobody. In a page's ``title`` "Parfum" or "Cologne" without more is no strength."""
    plain = _option_text(text)
    strengths, whom, alone = (
        {name for name, words in lists.items() if words.search(plain)}
        for lists in (_STRENGTHS, _WHOM, _ALONE)
    )
    return strengths or (set() if title else alone), whom


def _hinted(title: str) -> List[Set[str]]:
    """The strength that a page's title may mean by "Parfum" or "Cologne" alone, and for whom it may be
    by "Miss" or "King"; nothing where the title names one."""
    plain = _HOUSE.sub(" ", _option_text(title))
    latin, may = _ARABIC_WORDS.sub(" ", plain), []
    for sure, words in ((_STRENGTHS, _ALONE), (_WHOM, _MAY_BE)):
        if any(name.search(plain) for name in sure.values()):
            words = {}
        said = {name for name, word in words.items() if word.search(latin)}
        # in a title of two languages the Arabic word is the Latin one over again
        may.append(said or {name for name, word in words.items() if word.search(plain)})
    return may


def _names() -> Tuple["re.Pattern[str]", ...]:
    """The words for a strength and for the people."""
    return (*_STRENGTHS.values(), *_ALONE.values(), *_WHOM.values())


def _without_extras(text: str) -> str:
    """An option's text without "+ free delivery", "with a gift bag", "(+2 BD)" ..."""
    return _STILL_ONE.sub(
        lambda m: " " if _EXTRA.search(m.group()) else m.group(), _option_text(text)
    )


def _bare(text: str) -> List[str]:
    """The size of a text and its words but for the extras, the strength, for whom it is and the words of
    a plain bottle."""
    rest = _without_extras(text)
    size = one_size(_parts(rest))[0]
    for words in (_WITHOUT, *_names()):
        rest = words.sub(" ", rest)
    # "Perfume" beside "EDT" may be another strength, a refillable bottle another article
    rest = _PLAIN_OPTION.sub(
        lambda m: m.group() if _TELLS.search(m.group()) else " ", rest
    )
    if size is not None:
        rest = "%d %s" % (size, _unsized(rest))
    return sorted(re.findall(r"\d+|[^\W\d_]+", rest))


def _differ(one: Tuple[Set[str], Set[str]], two: Tuple[Set[str], Set[str]]) -> bool:
    """Whether two texts name different strengths, or different people."""
    return any(a and b and a != b for a, b in zip(one, two, strict=True))


def says_more(text: str, title: str = "", stays: bool = False) -> bool:
    """Whether an option's text holds a word that no list knows: neither plain, nor one of the kinds'
    own, nor in the page's title. In one that stays, the words of a kind, gift, set, pcs ... are such
    words too, and so is a number that is no size, or more than one of something.
    """
    lists = (_WITHOUT, *_names(), _PACKED, _PLAIN_OPTION)
    text = _without_extras(text)
    if not stays:
        return _left_over(
            text, title, (*lists, *_KIND_WORDS.values(), _GIFT, _SET, _BOX)
        )
    words, numbers = set(_ODD.findall(text)), _numbers(text)
    # "24 Box" and "5" are no name of a page's perfume "24" or "No 5"; "212 Men" and "212 100ml" are
    named = words.intersection(_ODD.findall(_option_text(title))) or _IN_ML.search(text)
    if _MANY.search(text):
        return True
    if numbers and not (named and numbers <= _numbers(title)):
        return True
    return _left_over(text, title, lists)


def _numbers(text: str) -> Set[str]:
    """The numbers in a text that are no size and not the one of "1 bottle"."""
    return set(re.findall(r"\d+", _unsized(text)))


def _unsized(text: str) -> str:
    """A text without its sizes and without "1 bottle", "1 x"."""
    return _ONE.sub(" ", _IN_OZ.sub(" ", _IN_ML.sub(" ", _option_text(text))))


def _left_over(text: str, title: str, lists: Sequence["re.Pattern[str]"]) -> bool:
    """Whether ``text`` holds a word that is in none of the lists and not in the page's title."""
    rest = _unsized(text)
    for words in lists:
        rest = words.sub(" ", rest)
    known = _ODD.findall(_unsized(_without_extras(title)))
    return not set(known).issuperset(_ODD.findall(rest))


def newest_readings(
    rows: Iterable[Dict[str, Any]], seen: Callable[[Any], Optional[datetime]]
) -> List[Dict[str, Any]]:
    """The stored price rows without those that a later reading of their page has replaced.

    A rule that gives a page another market or size makes a second row; the old one stays in the
    store. A row counts as replaced when its shop and address have a row that was seen more than
    half a day later. ``seen`` reads a stored time (None when it cannot: the row stays).
    """
    read = [
        (
            row,
            (row.get("merchant_id"), row.get("canonical_url")),
            seen(row.get("last_seen")),
        )
        for row in rows
    ]
    newest: Dict[Any, datetime] = {}
    for _, page, at in read:
        if at is not None:
            newest[page] = max(at, newest.get(page, at))
    half_a_day = timedelta(hours=12)
    return [
        row for row, page, at in read if at is None or newest[page] - at <= half_a_day
    ]


COUNTS = (
    ("market", "second_page")
    + CODE_COUNTS
    + ("size_same", "size_none", "size_other", "options_lost")
    + tuple("option_" + kind for kind in KINDS)
    + ("option_last", "option_extra", "option_alone", "option_back", "option_blocked")
    + ("option_unknown", "option_page", "error")
)


def counts_line(counts: Dict[str, int]) -> str:
    """The counts as a log line shows them, in the order of COUNTS."""
    return " ".join("%s=%d" % (name, counts[name]) for name in COUNTS)


class RowRules:
    """The five rules for one shop's walk. ``modes`` gives each name of FLAGS off, dry or apply.

    A rule that is off is not asked and reads no field of a product. In dry it counts and today's
    value stays. A fault counts one error and today's value stays."""

    def __init__(self, modes: Dict[str, str]) -> None:
        self.modes = modes
        self.counts = dict.fromkeys(COUNTS, 0)
        self.skus: Dict[str, Set[Optional[str]]] = {}
        self.sets: Set[str] = set()
        #: only in dry: (kind, text) of the options that a reader of the log has to see; the kind is - for one
        #: that stays and last for one that goes because it may be other goods, with a title it stood under
        self.odd: Counter = Counter()
        self.under: Dict[str, str] = {}

    def _ask(
        self, rule: str, today: Any, answer: Callable[..., Any], *given: Any
    ) -> Any:
        if self.modes[rule] == "off":
            return today
        try:
            new = answer(*given)
        except Exception:  # noqa: BLE001 - a fault in a rule never changes a walk
            self.counts["error"] += 1
            return today
        return new if self.modes[rule] == "apply" else today

    def market(self, country: Any) -> Any:
        """The market of a price row."""
        return self._ask("market", country, self._market, country)

    def _market(self, country: Any) -> Any:
        code = market_code(country)
        self.counts["market"] += code != country
        return code

    def leaves_out(self, product: Dict[str, Any]) -> bool:
        """True when this page, known by its handle, makes no row."""
        return self._ask("second_page", False, self._leaves_out, product)

    def _leaves_out(self, product: Dict[str, Any]) -> bool:
        second = second_page(product.get("handle"))
        self.counts["second_page"] += second
        return second

    def options(
        self,
        title: str,
        variants: List[Any],
        gtins: List[Any],
        size_of: Callable[[str], Any],
    ) -> Tuple[List[Any], List[Any]]:
        """A page's options and their barcodes, without the options whose own title says that they are
        not the page's plain bottle: the page is then read as if they were not there. What the page's
        title says too is no reason, but for two sizes. ``size_of`` is the reader's own size of a text.

        No option gets a price that it has not today while a word of its text is unknown, while it names
        another strength than the title or other people, while the reader misreads its size, or on the
        page of a tester, a set, a refill ... whose options do not say so: it goes too, as ``last``. So
        does the only one left when it names no size and is not surely the title's bottle
        (_is_title_bottle), and one without a size that would now be the only such one beside others. And
        ``extra`` is "100ml with a free sample" beside "100ml", the same bottle without it: today the two
        of one size cost each other the price.
        """
        return self._ask(
            "option", (variants, gtins), self._options, title, variants, gtins, size_of
        )

    def _options(
        self,
        title: str,
        variants: List[Any],
        gtins: List[Any],
        size_of: Callable[[str], Any],
    ) -> Tuple[List[Any], List[Any]]:
        texts = [v.get("title") for v in variants]
        texts = [text[:TEXT_CUT] if isinstance(text, str) else "" for text in texts]
        kinds = [option_kinds(text) for text in texts]
        apart = [option_kinds(_unjoined(text, title)) for text in texts]
        joined = [said != its for said, its in zip(kinds, apart, strict=True)]
        extra = [_without_extras(text) != _option_text(text) for text in texts]
        own = set(option_kinds(title))
        # one that says itself tester, sample, set ... gets no new price, also where the title says it too
        says_so = [bool({*said} - {"care"}) for said in kinds]
        said_so = kinds
        kinds = [
            tuple(k for k in said if k in its and (k == "sizes" or k not in own))
            for said, its in zip(kinds, apart, strict=True)
        ]
        before = self._sizes_of(title, texts, size_of)
        # no size of its own today, or one that another option has too: no price in the app
        shared = [size is None or before.count(size) > 1 for size in before]
        if "care" in own:
            # beside the hair mist that the title names a body lotion goes
            care = _KIND_WORDS["care"]
            kinds = [
                said or (("care",) if alike and _says_else(text, title, care) else ())
                for said, alike, text in zip(kinds, shared, texts, strict=True)
            ]
        named, claims = _claims(title, title=True), [_claims(text) for text in texts]
        other = [
            any(a - b and (b or len(a) > 1) for a, b in zip(its, named, strict=True))
            for its in claims
        ]
        # no new price for these: the title's "Parfum" may be another strength, "5/100ml" two sizes
        hinted = _hinted(title)
        unsure = [
            one
            or any(
                may and says and says != may
                for may, says in zip(hinted, its, strict=True)
            )
            for one, its in zip(joined, claims, strict=True)
        ]
        # ... nor for one whose size the reader misreads, unless the size rule reads it, nor on the page
        # of a tester, a sample, a set, a refill or a flawed bottle when no option says that it is one
        silent = bool(own.difference({"sizes", "care"}, *said_so))
        ours = self.modes["size"] == "apply"
        misread = [
            silent or _misread(text, n, ours)
            for text, n in zip(texts, before, strict=True)
        ]
        # what an option does not name it has from the title
        claims = [
            tuple(a or b for a, b in zip(its, named, strict=True)) for its in claims
        ]
        # on the page of a hair mist a perfume is another product
        goods = (_SCENT, *_STRENGTHS.values(), *_ALONE.values())
        rest = _OIL.sub(" ", _option_text(title))
        oil = rest != _option_text(title) and not (named[0] or _SCENT.search(rest))
        goods = goods if "care" in own or oil else ()
        odd = [
            other[n]
            or says_more(text, title, stays=True)
            or _says_else(text, title, *goods)
            for n, text in enumerate(texts)
        ]
        if any(extra):
            # the same text but for the extra, a strength, the people
            same = [(_bare(text), its) for text, its in zip(texts, claims, strict=True)]
            plain = [its for n, its in enumerate(same) if not (extra[n] or odd[n])]
            for n, (words, its) in enumerate(same):
                beside = [whose for of, whose in plain if of == words]
                free = kinds[n] or not shared[n] or all(_differ(its, a) for a in beside)
                if extra[n] and not free:
                    kinds[n] = ("extra",)
        if any(kinds):
            kinds = [
                said or (("last",) if alien and alike else ())
                for said, alien, alike in zip(kinds, other, shared, strict=True)
            ]
        doubt = [-1]
        while doubt:
            stay = [n for n, said in enumerate(kinds) if not said]
            after = self._sizes_of(title, [texts[n] for n in stay], size_of)
            last = len(texts) > len(stay) == 1
            # a price that is not in the app today: alone in its size now, or the last one of several
            gains = [
                shared[n] and after.count(size) == 1 and (last or size is not None)
                for n, size in zip(stay, after, strict=True)
            ]
            doubtful = {
                n for n in stay if odd[n] or says_so[n] or unsure[n] or misread[n]
            }
            doubt = [
                n for n, gain in zip(stay, gains, strict=True) if gain and n in doubtful
            ]
            if not (doubt or last) and before.count(None) > 1 == after.count(None):
                doubt.append(stay[after.index(None)])
            if last and before[stay[0]] is None:
                gone = {kind for said in kinds for kind in said}
                text = texts[stay[0]]
                # nor is it when it is alone because one went that may be the title's bottle
                unclear = any(
                    one and said == ("last",)
                    for one, said in zip(unsure, kinds, strict=True)
                )
                if unclear or not self._is_title_bottle(text, title, after[0], gone):
                    doubt = stay
            for n in doubt:
                kinds[n] = ("last",)
        for n, said in enumerate(kinds):
            if said:
                # alone in its size: stored as the plain bottle today
                alone = not shared[n]
                large = alone and said[0] == "sample" and before[n] >= 30
                self._note(said[0], texts[n], title, large)
                self.counts["option_" + said[0]] += 1
                self.counts["option_alone"] += alone
        for n, size, gain in zip(stay, after, gains, strict=True):
            same = [odd[m] for m, its in zip(stay, after, strict=True) if its == size]
            # an odd one beside a plain bottle of its size, or both without one: neither has a price
            blocks = odd[n] and not all(same)
            unknown = odd[n] and size is not None and len(same) == 1
            if blocks or unknown:
                self._note("-", texts[n], title)
            # a new price: the title's size, or a text that says more than its size, strength and people
            if gain and (before[n] is None or _left_over(texts[n], title, _names())):
                self._note("new", texts[n], title)
            self.counts["option_blocked"] += blocks
            self.counts["option_unknown"] += unknown
            self.counts["option_back"] += gain
        return [variants[n] for n in stay], [gtins[n] for n in stay]

    def _is_title_bottle(
        self, text: str, title: str, size: Optional[int], gone: Set[str]
    ) -> bool:
        """Whether the last of several options, whose size the reader takes from the page's title, is
        the title's bottle. Its text names the title's size; or the title is one bottle, or names no
        size, and the reader reads that size from it (59 in "60ml / 2 oz") or none. The size is the sample's
        or the refill's when the title says that it is one, and under 20 ml when one of the others was one.
        Beside a set a box is the box of a dozen (``gone``: what the others were). With the size rule at
        apply the reader reads the size that the text names, whatever it is.
        """
        own = one_size(text)[0]
        whole, why = one_size(_STILL_ONE.sub(" ", _option_text(title)))
        if own is not None:
            return own in (size, whole) or self.modes["size"] == "apply"
        if why not in ("one", "no_size") or (
            size and abs(size - (whole or 0)) * 20 > size
        ):
            return False
        small = {"sample", "refill"}
        if small & {*option_kinds(title)} or (gone & small and whole and whole < 20):
            return False
        return not ("set" in gone and _BOX.search(_option_text(text)))

    def _note(self, kind: str, text: str, title: str, large: bool = False) -> None:
        """Keeps a text for the log while the rule counts: every one that stays and is odd or gets a new
        price, every last one and every extra, and of those that go for what they say the ones with a word
        that no list knows, with signs or sizes only, of a kind that the title says, or large.
        """
        if self.modes["option"] != "dry":
            return
        plain = _option_text(text)
        signs = kind in ("set", "sizes") and not (
            _SET.search(plain) or _KIND_WORDS["set"].search(plain)
        )
        always = ("-", "new", "last", "extra", *option_kinds(title))
        if kind in always or signs or large or says_more(text, title):
            self.odd[kind, text] += 1
            self.under.setdefault(text, title)

    def shown(self, most: int) -> List[Tuple[Tuple[str, str], int]]:
        """At most ``most`` of the texts kept for the log, the frequent ones first: those that go, the
        doubtful kinds before the others, then those that stay, which have half of the places when there
        are as many. One with a new price comes first of these; it and a last one stand with the end of a
        title they stood under."""
        ranked = self.odd.most_common()
        stay = [entry for entry in ranked if entry[0][0] in ("-", "new")]
        stay.sort(key=lambda entry: entry[0][0] != "new")
        go = [entry for entry in ranked if entry[0][0] not in ("-", "new")]
        go.sort(key=lambda entry: entry[0][0] not in ("last", "sizes", "set"))
        out = []
        for (kind, text), count in (
            go[: max(most - len(stay), (most + 1) // 2)] + stay
        )[:most]:
            if kind in ("last", "new"):
                own = text[:60]
                text = "%s | %s" % (own, self.under[text][len(own) - 77 :])
            out.append(((kind, text), count))
        return out

    @staticmethod
    def _sizes_of(
        title: str, texts: List[str], size_of: Callable[[str], Any]
    ) -> List[Any]:
        """As the strict mapper: each option's own size, the title's for a single one that names none."""
        sizes = [size_of(text) for text in texts]
        return [size_of(title)] if sizes == [None] else sizes

    def page(self, name: str, product: Dict[str, Any], size: Optional[int]) -> None:
        """Counts a page of one price whose attributes say tester, sample, refill or a flawed bottle and
        whose name does not. The page stays."""
        if size is not None:
            self._ask("option", None, self._page, name, product)

    def _page(self, name: str, product: Dict[str, Any]) -> None:
        said: Set[str] = set()
        attributes = product.get("attributes")
        for entry in attributes if isinstance(attributes, list) else ():
            for term in entry.get("terms") or ():
                said.update(option_kinds(str(term.get("name"))))
        said &= {
            "tester",
            "sample",
            "refill",
            "flawed",
        }  # a set or a soap: notes and "8+ hours"
        self.counts["option_page"] += bool(said.difference(option_kinds(name)))

    def named(self, product_id: str, title: Any) -> None:
        """Notes a product that one of the shop's pages sells as a set or with something added."""
        self._ask("codes", None, self._named, product_id, title)

    def _named(self, product_id: str, title: Any) -> None:
        if one_size(title)[1] in ("several", "added"):
            self.sets.add(product_id)

    def met(self, size_id: str, sku: Optional[str]) -> None:
        """Notes the SKU that a page gave a size row; a row keeps the first page's only."""
        if self.modes["codes"] != "off":
            self.skus.setdefault(size_id, set()).add(sku)

    def fill_codes(self, rows: Dict[str, Dict[str, Any]]) -> None:
        """Writes the shop's barcodes into its size rows without one, once its feed is read to the end."""
        for size_id, code in self._ask("codes", {}, self._codes, rows).items():
            rows[size_id]["gtin"] = code

    def _codes(self, rows: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
        from scripts import kb_seed_common as common

        kb = common.kb_leaf()
        empty = {
            size_id: skus
            for size_id, skus in self.skus.items()
            if rows[size_id]["gtin"] is None
        }
        taken = [row["gtin"] for row in rows.values() if row["gtin"]]
        codes, counts = shop_codes(empty, kb.gtin_check_digit_ok, taken)
        # the store has no row of its own for a set: its barcode would stand on the single bottle's
        single = {
            size_id: code
            for size_id, code in codes.items()
            if rows[size_id]["product_id"] not in self.sets
        }
        counts.update(codes_found=len(single), codes_of_sets=len(codes) - len(single))
        self.counts.update(counts)
        return single

    def size(self, text: Any, today: Optional[int]) -> Optional[int]:
        """The size of a page that has one text."""
        return self.sizes(text, [None], [today])[0]

    def sizes(
        self, title: Any, options: Sequence[Any], today: List[Optional[int]]
    ) -> List[Optional[int]]:
        """The sizes of a page's options: an option's own; the title's for a single option that names
        none. None for every option of a page whose title names a set or a pack, and for a single
        option when the title names something added; while the option rule is at apply too a bag or a
        free gift is nothing added."""
        return self._ask("size", today, self._sizes, title, options, today)

    def _sizes(
        self, title: Any, options: Sequence[Any], today: List[Optional[int]]
    ) -> List[Optional[int]]:
        if self.modes["option"] == "apply" and isinstance(title, str):
            # one bottle and its bag, and "No 5/100ml", as the option rule reads them
            options = [
                (
                    _STILL_ONE.sub(" ", _unjoined(text, title))
                    if isinstance(text, str)
                    else text
                )
                for text in options
            ]
            left = _STILL_ONE.sub(" ", _option_text(title))
            # two sizes are left: what went was no bag but a second thing, "100ml with pouch 10ml"
            title = title if one_size(left)[1] == "many" else left
        whole, why = one_size(title)
        none = why == "several" or why == "added" and len(options) == 1
        new = []
        for text in options:
            own, reason = one_size(_parts(text) if isinstance(text, str) else text)
            if reason == "no_size" and len(options) == 1:
                own = whole
            new.append(None if none else own)
        for size, before in zip(new, today, strict=True):
            if size == before:
                self.counts["size_same"] += 1
            else:
                self.counts["size_none" if size is None else "size_other"] += 1
            # the strict mapper refuses options of one size; counted when today it does not
            self.counts["options_lost"] += new.count(size) > 1 >= today.count(before)
        return new
