"""CK2b part one: the dry run of the new store key over the relay's private export (counts only).

Run by hand from the repository root:
    python -m scripts.kb_parse_dry_run PRIVATE_FILE

PRIVATE_FILE is ONE UTF-8 JSON object of exactly this shape (the relay's own read of the store, handed over
as a private file that never enters the repository or any public text):
    {"products": [[id, brand, name, concentration, audience], ...],
     "variants": [[id, product_id, size_ml], ...]}
id and product_id are strings; brand, name, concentration and audience are strings or null; size_ml is null
or an int from 1 to 9999 (a bool is no int). Any other key or value, a missing file or bad JSON: exit 2 with
one line on stderr naming the problem kind (missing file, bad JSON, wrong shape), no input text and no
traceback.

Work: each product row is read by parse_listing(brand, name) (stored rows keep no variant text) and gets its
new product key; each variant row gets store_variant_key(the new key of its product, that Parsed with
size_ml set to the stored size). Output: ONE JSON object of ints, keys in the fixed order DRY_KEYS, on
stdout only: the script writes no file. Never a name, a brand, an id, a key, a house word or a sample text.
It opens no connection and reads no setting.

The counts, by group:
  rows: products, variants.
  parse, a partition of the products: keyed (a new product key); refused_<reason> for a listing with no key
    (the module's reasons, refused_fault for a fault); copy_waits for a copy (no key until CK3a);
    refused_too_long for a key over 512 characters.
  copies, over the rows read: copy_waits, copy_by_words, copy_by_maker, copy_doubt.
  pack, concentration, audience, joins, house and sizes count the keyed rows only: pack_<kind> and
    pack_waits (a tester or a sample: its variants wait); conc_stored_null, conc_new_null, conc_same,
    conc_changed (both stated and different), conc_conflict; aud_men, aud_women, aud_unisex, aud_unknown;
    keys_distinct, join_groups, join_rows, join_largest (new product keys shared by two or more stored ids);
    house_same and house_changed (the stored id's house part against the new house); house_alias_left (a
    stored house part that is an alias canonical where the new house is not); split_brand_word (a core that
    still holds a word of its own brand, padding words aside: an upper bound of the keys that would split,
    Q9); size_decimal, size_many.
  display, per name and brand text (for APPLY): name_display_changed, brand_display_changed, display_emptied,
    display_over_bound (a name over 256 or a brand over 128 characters after display_text).
  marks, per name and brand text (3.8): text_with_lrm_rlm (U+200E, U+200F), text_with_alm (U+061C),
    text_with_number_sign (U+0600 to U+0605), text_with_bidi_controls (U+202A to U+202E, U+2066 to U+2069),
    marked_with_arabic and marked_without_arabic (a text with any of these marks, with or without an
    Arabic letter).
  variants: variants_keyed; variants_waits (its product gives no variant key: a copy, a tester or a sample,
    or a product with no key); variants_size_dash (a keyed variant whose size part is "-"); variants_orphan
    (its product id is not among the products).
"""
import argparse
import collections
import dataclasses
import json
import sys
import unicodedata

from app.services import kb_parse as kp
from app.services import kb_text_clean as ktc

PRODUCTS = "products"
VARIANTS = "variants"
DRY_KEYS = (
    "products", "variants",
    "keyed", "refused_not_text", "refused_placeholder", "refused_non_latin_title", "refused_no_house",
    "refused_no_core", "refused_too_long", "refused_fault",
    "copy_waits", "copy_by_words", "copy_by_maker", "copy_doubt",
    "pack_bottle", "pack_tester", "pack_decant_sample", "pack_set", "pack_refill", "pack_oil", "pack_body",
    "pack_waits",
    "conc_stored_null", "conc_new_null", "conc_same", "conc_changed", "conc_conflict",
    "aud_men", "aud_women", "aud_unisex", "aud_unknown",
    "keys_distinct", "join_groups", "join_rows", "join_largest",
    "house_same", "house_changed", "house_alias_left", "split_brand_word",
    "size_decimal", "size_many",
    "name_display_changed", "brand_display_changed", "display_emptied", "display_over_bound",
    "text_with_lrm_rlm", "text_with_alm", "text_with_number_sign", "text_with_bidi_controls",
    "marked_with_arabic", "marked_without_arabic",
    "variants_keyed", "variants_waits", "variants_size_dash", "variants_orphan",
)

_LRM_RLM = frozenset("\U0000200e\U0000200f")
_ALM = "\U0000061c"
_NUMBER_SIGNS = frozenset(chr(cp) for cp in range(0x0600, 0x0606))
_BIDI_CONTROLS = frozenset(chr(cp) for cp in list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A)))
_ARABIC_BLOCKS = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
_NAME_BOUND = 256
_BRAND_BOUND = 128


def _arabic_letter(text):
    for ch in text:
        cp = ord(ch)
        if cp >= 0x0600 and unicodedata.category(ch)[0] == "L":
            if any(low <= cp <= high for low, high in _ARABIC_BLOCKS):
                return True
    return False


def _fail(kind):
    sys.stderr.write("dry run: %s\n" % kind)
    return 2


def _size_ok(value):
    return value is None or (isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 9999)


def _shape(data):
    """(products, variants) when the data has exactly the shape of the docstring, else None."""
    if not isinstance(data, dict) or set(data) != {PRODUCTS, VARIANTS}:
        return None
    products, variants = data[PRODUCTS], data[VARIANTS]
    if not isinstance(products, list) or not isinstance(variants, list):
        return None
    for row in products:
        if not (isinstance(row, list) and len(row) == 5 and isinstance(row[0], str)
                and all(v is None or isinstance(v, str) for v in row[1:])):
            return None
    for row in variants:
        if not (isinstance(row, list) and len(row) == 3 and isinstance(row[0], str) and isinstance(row[1], str)
                and _size_ok(row[2])):
            return None
    return products, variants


def _keyed(counts, pid, brand, stored_conc, parsed):
    """The groups that count the keyed rows only."""
    counts["pack_" + parsed.pack_kind] += 1
    if "pack_waits" in parsed.review:
        counts["pack_waits"] += 1
    if stored_conc is None:
        counts["conc_stored_null"] += 1
    if parsed.concentration is None:
        counts["conc_new_null"] += 1
    if stored_conc is not None and parsed.concentration is not None:
        counts["conc_same" if stored_conc == parsed.concentration else "conc_changed"] += 1
    if "concentration_conflict" in parsed.review:
        counts["conc_conflict"] += 1
    counts["aud_" + (parsed.audience or "unknown")] += 1
    parts = pid.split("|")
    stored_house = parts[1] if len(parts) > 1 else ""
    counts["house_same" if stored_house == parsed.house_key else "house_changed"] += 1
    if stored_house in kp.ALIAS_CANONICALS and parsed.house_key not in kp.ALIAS_CANONICALS:
        counts["house_alias_left"] += 1
    brand_run = kp.brand_words(brand)
    own_words = set(brand_run) - kp.PADDING_WORDS
    core = parsed.name_core
    if own_words & set(core):
        counts["split_brand_word"] += 1
    for flag in ("size_decimal", "size_many"):
        if flag in parsed.review:
            counts[flag] += 1


def _display(counts, name, brand):
    """The display group: what the cleaner's display_text would change, empty or push over the bound."""
    for text, key, bound in ((name, "name_display_changed", _NAME_BOUND), (brand, "brand_display_changed", _BRAND_BOUND)):
        if not isinstance(text, str):
            continue
        shown = ktc.display_text(text)
        if shown != text:
            counts[key] += 1
        if text and not shown:
            counts["display_emptied"] += 1
        if len(shown) > bound:
            counts["display_over_bound"] += 1


def _marks(counts, text):
    """The marks group (3.8) for one name or brand text."""
    if not isinstance(text, str):
        return
    lrm_rlm = any(ch in _LRM_RLM for ch in text)
    alm = _ALM in text
    number_sign = any(ch in _NUMBER_SIGNS for ch in text)
    bidi = any(ch in _BIDI_CONTROLS for ch in text)
    counts["text_with_lrm_rlm"] += lrm_rlm
    counts["text_with_alm"] += alm
    counts["text_with_number_sign"] += number_sign
    counts["text_with_bidi_controls"] += bidi
    marked = lrm_rlm or alm or number_sign or bidi
    if marked:
        counts["marked_with_arabic" if _arabic_letter(text) else "marked_without_arabic"] += 1


def count(products, variants):
    """The counts of DRY_KEYS for well-shaped rows, as the docstring says: ints only, never a text."""
    counts = dict.fromkeys(DRY_KEYS, 0)
    counts["products"], counts["variants"] = len(products), len(variants)
    read = {}
    groups = collections.Counter()
    for pid, brand, name, stored_conc, _stored_audience in products:
        parsed = kp.parse_listing(brand, name)
        key = kp.store_product_key(parsed)
        if not parsed.ok:
            slot = "refused_" + str(parsed.reason)
            counts[slot if slot in counts else "refused_fault"] += 1
        elif parsed.copy_signal is not None:
            counts["copy_waits"] += 1
        elif key is None:
            counts["refused_too_long"] += 1
        else:
            counts["keyed"] += 1
            _keyed(counts, pid, brand, stored_conc, parsed)
            groups[key] += 1
        if parsed.ok:
            if parsed.copy_signal == "words":
                counts["copy_by_words"] += 1
            elif parsed.copy_signal == "maker":
                counts["copy_by_maker"] += 1
            if "copy_doubt" in parsed.review:
                counts["copy_doubt"] += 1
        _display(counts, name, brand)
        for text in (name, brand):
            _marks(counts, text)
        read[pid] = (parsed, key)
    counts["keys_distinct"] = len(groups)
    shared = [n for n in groups.values() if n > 1]
    counts["join_groups"], counts["join_rows"] = len(shared), sum(shared)
    counts["join_largest"] = max(shared) if shared else 0
    for _variant_id, product_id, size in variants:
        if product_id not in read:
            counts["variants_orphan"] += 1
            continue
        parsed, key = read[product_id]
        vkey = kp.store_variant_key(key, dataclasses.replace(parsed, size_ml=size)) if key is not None else None
        if vkey is None:
            counts["variants_waits"] += 1
        else:
            counts["variants_keyed"] += 1
            if vkey.endswith("|-"):
                counts["variants_size_dash"] += 1
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description="CK2b dry run of the new store key: counts only, never a name.")
    parser.add_argument("private_file", help="the relay's private JSON export")
    args = parser.parse_args(argv)
    try:
        with open(args.private_file, "rb") as handle:
            raw = handle.read()
    except OSError:
        return _fail("missing file")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return _fail("bad JSON")
    rows = _shape(data)
    if rows is None:
        return _fail("wrong shape")
    text = json.dumps(count(*rows))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
