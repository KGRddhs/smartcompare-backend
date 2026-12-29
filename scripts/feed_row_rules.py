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
_AMOUNT = r"(?<![\d\u2044])(?<!\d[.,])(\d{1,4}(?:[.,]\d{1,2})?|[.,]\d{1,2})\)? ?-? ?"
_IN_ML, _IN_OZ = re.compile(_AMOUNT + _ML), re.compile(_AMOUNT + _OZ)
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
            r"\blot de \w|\b(?:box|case|pack|lot) of (?!1\b|one\b)\w",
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
    r"\)? ?(?:ed[ptc] )?(?:&|and\b|with\b|\u0645\u0639\b|\u0648(?= |\u0639\u0637\u0631|"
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
_CHOICE = re.compile(
    r"(?<![\w.,])\d{1,3}(?: ?(?:/|&|\bor\b|\band\b|\bto\b|\bou\b|\u0623\u0648|\u0627\u0648|\u0648) ?"
    r"|-|(?:, ?\d{1,3}){1,8}, ?)\d{1,3} ?" + _UNIT
)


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
    price_service.extract_size_ml_any reads them. The first TEXT_CUT characters are read.
    """
    from app.services import price_service as ps

    if not isinstance(text, str):
        return None, "no_size"
    plain = _plain_text(text)
    if _SEVERAL.search(plain):
        return None, "several"
    if _ADDED.search(plain):
        return None, "added"
    sizes = {_number(m) for m in _IN_ML.finditer(plain)} - {0}
    if not sizes:
        ounces = {_number(m) for m in _IN_OZ.finditer(plain)} - {0}
        sizes = {ps.extract_size_ml_any("%s oz" % ounce) for ounce in ounces}
    if not sizes:
        return None, "no_size"
    if len(sizes) > 1 or _CHOICE.search(plain):
        return None, "many"
    size = sizes.pop()
    if size != int(size) or size > LARGEST:
        return None, "odd"
    return int(size), "one"


#: what an option's own title says when it is not the page's plain bottle, in the order of the counts
KINDS = ("tester", "sample", "refill", "set", "care", "flawed")


def _word(latin: str, arabic: str) -> "re.Pattern[str]":
    """One of these as a whole word, also right behind the "ml" of a size; an Arabic one also behind
    "and", "the", "for" and "with", which are written on it."""
    return re.compile(
        rf"(?:(?<![a-z])|(?<=ml))(?:{latin})(?![a-z])"
        rf"|(?:(?<![\u0621-\u064a])|(?<=[0-9]\u0645\u0644))\u0648?(?:\u0628?\u0627\u0644|\u0644\u0644|[\u0628\u0644])?(?:{arabic})(?![\u0621-\u064a])"
    )


#: the words of each kind; a set is also what one_size calls several or added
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
        r"(?<!with )gift[ -]?packs?|hampers?|(?<=ml )w/ ?[0-9]+ ?ml",
        r"\u0628\u0627\u0642[\u0629\u0647]|\u0628\u0627?\u0643\u064a?\u062c(?:\u0627\u062a)?(?! (?:\u0627\u0644)?\u062c\u062f\u064a\u062f)|\u062d\u0628\u062a\u0627\u0646",
    ),
    "care": _word(
        r"(?:hair|body|beard|shower|bath|hand|face|room|linen|fabric|car|home|pillow|clothes)[ -]?"
        r"(?:(?:&|and) ?(?:body|hair) ?)?"
        r"(?:mists?|sprays?|perfumes?|fragrances?|lotions?|creams?|gels?|wash|oils?|butters?|milks?"
        r"|scrubs?|powders?|fresheners?|splash(?:es)?)"
        r"|(?<!fine[ -])mists?|lotions?|d[e\u00e9]o(?:s|dorants?)?|anti[ -]?perspirants?|after[ -]?shaves?|shampoos?"
        r"|conditioners?|soaps?|candles?|diffusers?|fresheners?|savons?|bougies?|gel douche",
        r"\u0644\u0648\u0634\u0646|\u0634\u0627\u0645\u0628\u0648|\u0635\u0627\u0628\u0648\u0646[\u0629\u0647]?|\u0634\u0645\u0639[\u0629\u0647]|\u0634\u0645\u0648\u0639|\u063a\u0633\u0648\u0644"
        r"|\u0641\u0648\u0627\u062d[\u0629\u0647]|\u0645\u0632\u064a\u0644 (?:\u0627\u0644)?\u062a?\u0639\u0631\u0642|\u062f\u064a\u0648\u062f\u0631\u0627?\u0646\u062a"
        r"|\u062f\u064a\u0648\u062f\u0648\u0631\u0627?\u0646\u062a|\u0634\u0627?\u0648\u0631 \u062c\u064a?\u0644|\u062c\u0644 (?:\u0627\u0644)?\u0627\u0633\u062a\u062d\u0645\u0627\u0645"
        r"|\u0645\u064a?\u0633\u062a|\u0628\u0648\u062f\u064a \u0633\u0628\u0631\u0627\u064a|\u0645\u062e\u0645\u0631\u064a[\u0629\u0647]|\u0628\u0639\u062f (?:\u0627\u0644)?\u062d\u0644\u0627\u0642[\u0629\u0647]"
        r"|(?:\u0639\u0637\u0631|\u0645\u0639\u0637\u0631|\u0628\u062e\u0627\u062e|\u0633\u0628\u0631\u0627\u064a|\u0632\u064a\u062a|\u0643\u0631\u064a\u0645|\u0631\u0630\u0627\u0630"
        r"|\u0645\u0631\u0637\u0628) (?:\u0627\u0644|\u0644\u0644)?(?:\u0634\u0639\u0631|\u062c\u0633\u0645|\u062c\u0648|\u0633\u064a\u0627\u0631[\u0629\u0647]|\u0645\u0641\u0627\u0631\u0634|\u0645\u0644\u0627\u0628\u0633"
        r"|\u063a\u0631\u0641[\u0629\u0647]?|\u0645\u0646\u0632\u0644)",
    ),
    "flawed": _word(
        r"un-?boxed|boxless|(?:no|with ?out|w/o(?:ut)?|missing|sans)[ -]"
        r"(?:the |its |an? |outer |original )?(?:box|cap|lid|packaging|bo[i\u00ee]te)(?! cadeau)"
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
    r"(?:(?<![a-z])(?:(?:no|non|not|never|without|w/o|sans)[ -]|un-)(?:an? |any |the |been )?"
    r"|(?<![\u0621-\u064a])\u0648?(?:\u0627\u0644)?(?:\u063a\u064a\u0631|\u0644\u064a\u0633[\u062a\u0629]?|\u0628\u062f\u0648\u0646|\u0628\u0644\u0627|\u062f\u0648\u0646|\u0645\u0648|\u0645\u0628|\u0645\u0634"
    r"|\u0642\u0627\u0628\u0644[\u0629\u0647]?|\u064a\u0645\u0643\u0646|[\u0627\u0625]\u0645\u0643\u0627\u0646\u064a[\u0629\u0647]) )\Z"
)
#: what can stand in the text of ONE bottle behind a plus or a "with", and "not a set"
_STILL_ONE = re.compile(
    r"(?:\+|&|(?<![a-z])(?:with|and)(?![a-z])) ?(?:(?:an?|the|its|free|gift|original) )*"
    r"(?:box|cap|bag|pouch|wrap(?:ping)?|shipping|delivery)(?![a-z]| of)"
    r"|\+ ?[0-9.,]+ ?(?:bh?d|aed|dhs?|sa?r|qa?r|kw?d|omr|usd)(?![a-z])"
    r"|\+ ?[0-9.,]+ ?(?:\u062f\.?\u0628|\u062f\u064a\u0646\u0627\u0631|\u0631\u064a\u0627\u0644|\u062f\u0631\u0647\u0645)"
    r"|(?:\+ ?|\u0645\u0639 )(?:\u0627\u0644)?(?:\u0639\u0644\u0628[\u0629\u0647]|\u0628\u0648\u0643\u0633|\u0643\u064a\u0633|\u063a\u0637\u0627\u0621?|\u062a\u063a\u0644\u064a\u0641"
    r"|\u062a\u0648\u0635\u064a\u0644)(?![\u0621-\u064a])"
    r"|(?<![a-z])(?:no|non|not)[ -](?:an? )?(?:gift )?set(?![a-z])"
)
#: the words of a plain option: its size, its strength, for whom it is, and what tells nothing
_PLAIN_OPTION = _word(
    r"mls?|oz|fl|sizes?|bottles?|spray|natural|vapo(?:risateur)?|eau|de|du|la|le|parfums?|toilette"
    r"|cologne|perfumes?|fragrance|ed[ptc]|extrait|for|pour|m[ae]ns?|wom[ae]ns?|lad(?:y|ies)|him|her"
    r"|homme|femme|unisex|default|title|new|sealed|original|authentic|full|regular|standard|with"
    r"|box|cap|and|the|in|(?:non[ -])?refillable|[mwfxld]",
    r"\u0645\u0644|\u0645\u0644\u0644|\u0645\u0644\u064a|\u0645\u0644\u0644\u064a|\u0639\u0637\u0631|[\u0627\u0623]?\u0648|\u062f\u0648|\u062f\u064a|\u0628\u0627\u0631\u0641\u064a\u0648\u0645"
    r"|\u0628\u0627\u0631\u0641\u0627\u0646|\u0628\u0631\u0641\u064a\u0648\u0645|\u062a\u0648\u0627\u0644\u064a\u062a|\u0643\u0648\u0644\u0648\u0646\u064a\u0627|\u0631\u062c\u0627\u0644|\u0631\u062c\u0627\u0644\u064a"
    r"|\u0646\u0633\u0627\u0621|\u0646\u0633\u0627\u0626\u064a|\u062c\u0646\u0633\u064a\u0646|\u0628\u062e\u0627\u062e|\u062d\u062c\u0645|\u062c\u062f\u064a\u062f|[\u0627\u0623]\u0635\u0644\u064a|\u0645\u0639"
    r"|\u0639\u0644\u0628[\u0629\u0647]|\u063a\u0637\u0627\u0621?",
)
#: known too, but no word of a plain bottle
_KNOWN = _word(
    r"gift|sets?|of|pcs|pieces?|coffrets?",
    r"\u0637\u0642\u0645|\u0647\u062f\u064a[\u0629\u0647]",
)
_ODD = re.compile(r"[^\W\d_]+|%")
#: two letters that a Persian keyboard writes in their own way
_PERSIAN = str.maketrans("\u06cc\u06a9", "\u064a\u0643")


def _option_text(text: str) -> str:
    return _plain_text(text).translate(_PERSIAN)


def option_kinds(text: str) -> Tuple[str, ...]:
    """What ``text`` says besides a plain bottle: the names of KINDS that it holds, in their order."""
    plain = _option_text(text)
    said = {
        kind
        for kind, words in _KIND_WORDS.items()
        if any(
            not _NOT.search(plain, 0, word.start()) for word in words.finditer(plain)
        )
    }
    left, cut = _STILL_ONE.subn(" ", plain)
    why = one_size(left)[1]
    if why in ("several", "added") or (cut and why == "many"):  # 100ml + pouch 10ml
        said.add("set")
    return tuple(kind for kind in KINDS if kind in said)


def says_more(text: str, title: str = "") -> bool:
    """Whether an option's text holds a word that no list knows: neither plain, nor one of the kinds'
    own, nor in the page's title."""
    return _left_over(text, title, (*_KIND_WORDS.values(), _KNOWN, _PLAIN_OPTION))


def _left_over(text: str, title: str, lists: Sequence["re.Pattern[str]"]) -> bool:
    """Whether ``text`` holds a word that is in none of the lists and not in the page's title."""
    rest = _option_text(text)
    for words in lists:
        rest = words.sub(" ", rest)
    return not set(_ODD.findall(_option_text(title))).issuperset(_ODD.findall(rest))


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
    + ("option_alone", "option_back", "option_unknown", "option_page", "error")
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
        #: only in dry: (kind, text) of the options with a word that no list knows; the kind is - for one that stays
        self.odd: Counter = Counter()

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
        title says too is no reason. The last of several options goes too when it would take the size
        of the page's title and may be other goods (_is_title_bottle). ``size_of`` is the reader's own size of a text, for the counts.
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
        if any(kinds):
            own = option_kinds(title)
            kinds = [tuple(kind for kind in said if kind not in own) for said in kinds]
        stay = [n for n, said in enumerate(kinds) if not said]
        before = self._sizes_of(title, texts, size_of)
        after = self._sizes_of(title, [texts[n] for n in stay], size_of)
        for said, size, text in zip(kinds, before, texts, strict=True):
            if said:
                self._note(said[0], text, title)
                self.counts["option_" + said[0]] += 1
                # alone in its size: stored as the plain bottle today
                self.counts["option_alone"] += (
                    size is not None and before.count(size) == 1
                )
        for n, size in zip(stay, after, strict=True):
            if size is None or after.count(size) > 1:
                continue
            if before[n] is None and not self._is_title_bottle(texts[n], title, size):
                stay = []
                continue
            self.counts["option_unknown"] += self._note("-", texts[n], title)
            # no size of its own today, or one that another option has too: no price in the app
            self.counts["option_back"] += (
                before[n] is None or before.count(before[n]) > 1
            )
        return [variants[n] for n in stay], [gtins[n] for n in stay]

    def _is_title_bottle(self, text: str, title: str, size: int) -> bool:
        """Whether the last of several options can take the size of the page's title: its own text
        names that very size, or no number and plain words only. With the size rule at apply the
        reader reads the size that the text names, whatever it is."""
        own = one_size(text)[0]
        if own is not None:
            return own == size or self.modes["size"] == "apply"
        return not any(map(str.isdigit, text)) and not _left_over(
            text, title, (_PLAIN_OPTION,)
        )

    def _note(self, kind: str, text: str, title: str) -> bool:
        """Whether the text holds a word that no list knows; while the rule counts it is kept for the log."""
        more = says_more(text, title)
        if more and self.modes["option"] == "dry":
            self.odd[kind, text] += 1
        return more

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
        option when the title names something added."""
        return self._ask("size", today, self._sizes, title, options, today)

    def _sizes(
        self, title: Any, options: Sequence[Any], today: List[Optional[int]]
    ) -> List[Optional[int]]:
        whole, why = one_size(title)
        none = why == "several" or why == "added" and len(options) == 1
        new = []
        for text in options:
            # the slash with which Shopify joins an option's parts is no choice of sizes
            text = text.replace(" / ", " | ") if isinstance(text, str) else text
            own, reason = one_size(text)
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
