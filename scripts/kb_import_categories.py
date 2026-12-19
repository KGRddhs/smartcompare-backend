"""IMPORT-1 step 1: one module per category for outside product records.

A category module answers, for one record: is it mine, is it an accessory, its ids, its size,
whether its price is in range, whether it is a copy, its pack, and the store rows the reader's
own builders give. PerfumeModule re-composes today's reader code; it never imports the walker
(cron_feed_walker): the guard order and the id helpers are written here and test rows hold them
equal to the walker's. The store module is reached only through common.kb_leaf(); every app
module is imported inside the method that needs it.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Tuple

from scripts import kb_import_record as rec

ML_MIN, ML_MAX = 1, 5000
RETAIL_ML_MAX = 250
AMOUNT_TOP = Decimal(10) ** 11
SKU_MAX = 128
IMPORT_RUNG = "expected_missing"
FRAGRANCE_CATEGORY = "fragrances"
COPY_PACKS = ("tester", "decant_sample", "set", "refill", "body")


@dataclass(frozen=True)
class SizeReading:
    """A size as a category module reads it: a value and its unit together, or neither."""

    value: Optional[Decimal]  # the size as the module reads it, in `unit`; None: no size
    unit: Optional[str]  # one of the record's SIZE_UNITS ("ml", "g", "oz", "pcs"); None with value None

    def __post_init__(self) -> None:
        if (self.value is None) != (self.unit is None):
            raise ValueError("a size reading holds a value and a unit together, or neither")

    @property
    def ml(self) -> Optional[int]:
        if self.unit != "ml" or self.value is None or self.value != self.value.to_integral_value():
            return None
        return int(self.value)

    @property
    def grams(self) -> Optional[Decimal]:
        return self.value if self.unit == "g" else None


def _ml(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and ML_MIN <= value <= ML_MAX else None


def _conc(pid: str) -> Optional[str]:
    conc = pid.split("|")[3]
    return None if conc == "-" else conc


def _common() -> Any:
    from scripts import kb_seed_common as common

    return common


class CategoryModule:
    """The closed answer for every question; a live category overrides them."""

    name = ""
    live = False
    attribute_list: Tuple[str, ...] = ()
    record_not_retail: Tuple[str, ...] = ("tester", "gift_set", "sample", "decant")
    module_not_retail: Tuple[str, ...] = ()
    hold_words: Tuple[str, ...] = ()   # the category's own hold words (the judge's one door)

    def signal(self, record: Any) -> bool:
        return False

    def is_accessory(self, record: Any) -> bool:
        return False

    def parse(self, record: Any) -> Any:
        return None

    def product_key(self, record: Any) -> Optional[str]:
        return None

    def variant_key(self, record: Any, product_key: Any) -> Optional[str]:
        return None

    def size(self, record: Any) -> SizeReading:
        return SizeReading(None, None)

    def size_required(self, record: Any) -> bool:
        return True

    def over_retail(self, size: SizeReading) -> bool:
        return False

    def key_hold(self, record: Any) -> Optional[str]:
        return None

    def price_ok(self, amount: Any, currency: Any) -> bool:
        return False

    def is_copy(self, record: Any) -> bool:
        return False

    def pack(self, record: Any) -> Optional[str]:
        return None

    def product_row(self, record: Any, product_key: Any) -> Optional[Dict[str, Any]]:
        return None

    def build_rows(self, record: Any, verdict: Any, row: Any, stamp: Any = None
                   ) -> Tuple[Any, Any, List[Dict[str, Any]]]:
        return None, None, []


class NotLiveModule(CategoryModule):
    """A category in the table that is not live yet: its records are held category_not_live."""

    def __init__(self, name: str, attribute_list: Tuple[str, ...]) -> None:
        self.name = name
        self.live = False
        self.attribute_list = tuple(attribute_list)


class PerfumeModule(CategoryModule):
    """Today's perfume code (the reader's signal, guards, ids, size reader and builders)."""

    name = "perfume"
    live = True
    attribute_list = ("concentration_text", "gender_text", "inspired")
    record_not_retail = ("tester", "gift_set", "refill", "sample", "decant")
    module_not_retail = COPY_PACKS

    @staticmethod
    def _title(record: Any) -> str:
        title = record.product.title_text
        return title if isinstance(title, str) else ""

    def surface(self, record: Any) -> str:
        parts = (record.product.title_text, record.product.category_text,
                 record.attributes.get("concentration_text") if record.attributes.name == "perfume" else None)
        return " ".join(p for p in parts if isinstance(p, str) and p)

    def signal(self, record: Any) -> bool:
        from scripts import seed_spec_spine as ssp

        return bool(ssp._has_fragrance_signal(self.surface(record)))

    def is_accessory(self, record: Any) -> bool:
        from app.services import price_service as ps

        return bool(ps.is_accessory_for_category(self._title(record), FRAGRANCE_CATEGORY))

    def guard(self, record: Any) -> Optional[str]:
        """The walker's three guard calls in its order: the count key of the first that fails."""
        from app.services import price_service as ps

        if not self.signal(record):
            return "non_fragrance"
        if ps.is_counterfeit_listing(self._title(record)):
            return "counterfeit"
        if self.is_accessory(record):
            return "accessory"
        return None

    def parse(self, record: Any) -> Any:
        from app.services import kb_parse as kp

        brand = record.product.brand_text
        brand = brand.strip() if isinstance(brand, str) else ""
        return kp.parse_listing(brand, self._title(record), record.variant.option_text)

    def product_key(self, record: Any) -> Optional[str]:
        brand = record.product.brand_text
        if not isinstance(brand, str) or not brand.strip():
            return None
        return _common().kb_leaf().kb_product_id(brand.strip(), self._title(record))

    def _variant_id(self, product_key: Any, size_ml: Any) -> Optional[str]:
        if not isinstance(product_key, str):
            return None
        return _common().kb_leaf().kb_variant_key(product_key, _conc(product_key), _ml(size_ml))

    def variant_key(self, record: Any, product_key: Any) -> Optional[str]:
        return self._variant_id(product_key, self.size(record).ml)

    def size(self, record: Any) -> SizeReading:
        value, unit = record.variant.size_value, record.variant.size_unit
        if value is None or unit not in ("ml", "g", "oz"):
            return SizeReading(None, None)
        try:
            number = Decimal(value)
        except (InvalidOperation, ValueError):
            return SizeReading(None, None)
        if unit == "g":
            return SizeReading(number, "g")
        if unit == "ml":
            if number != number.to_integral_value():
                return SizeReading(None, None)
            whole = int(number)
            if not ML_MIN <= whole <= ML_MAX:
                return SizeReading(None, None)
            text = "%d ml" % whole
        else:
            text = "%s oz" % value
        from app.services import price_service as ps

        ml = ps.extract_size_ml_any(text)
        good = isinstance(ml, int) and not isinstance(ml, bool) and ml >= 1
        return SizeReading(Decimal(ml), "ml") if good else SizeReading(None, None)

    def over_retail(self, size: SizeReading) -> bool:
        return size.unit == "g" or (size.unit == "ml" and size.value is not None and size.value > RETAIL_ML_MAX)

    def price_ok(self, amount: Any, currency: Any) -> bool:
        return isinstance(amount, Decimal) and amount.is_finite() and Decimal(0) < amount < AMOUNT_TOP

    def is_copy(self, record: Any) -> bool:
        from app.services import price_service as ps

        if ps.is_counterfeit_listing(self._title(record)):
            return True
        if record.attributes.name == "perfume" and record.attributes.get("inspired") is True:
            return True
        return self.parse(record).copy_signal is not None

    def pack(self, record: Any) -> Optional[str]:
        return self.parse(record).pack_kind

    def product_row(self, record: Any, product_key: Any) -> Optional[Dict[str, Any]]:
        kb = _common().kb_leaf()
        brand = record.product.brand_text
        if not isinstance(product_key, str) or not isinstance(brand, str):
            return None
        gtin = record.identifiers.gtin
        good_gtin = isinstance(gtin, str) and kb.gtin_check_digit_ok(gtin)
        return kb.build_product_row(id=product_key, brand=brand.strip(), name=self._title(record),
                                    concentration=_conc(product_key),
                                    identity_confidence="high" if good_gtin else "medium",
                                    updated_at=rec.observed_at_of(record))

    def build_rows(self, record: Any, verdict: Any, row: Any, stamp: Any = None
                   ) -> Tuple[Any, Any, List[Dict[str, Any]]]:
        """(product, variant, offers) with the reader's arguments; offers only for a fresh record.
        A stamp (an aware datetime) is every offer's first_seen and last_seen; captured_at stays the
        record's own time. None keeps today's rows."""
        if getattr(verdict, "state", None) != "accepted" or not isinstance(row, Mapping):
            return None, None, []
        kb = _common().kb_leaf()
        pid, vid = verdict.product_id, verdict.variant_id
        product = self.product_row(record, pid)
        if product is None or not isinstance(vid, str):
            return product, None, []
        observed = rec.observed_at_of(record)
        conc = _conc(pid)
        ml = _ml(verdict.size_ml)
        gtin = record.identifiers.gtin
        gtin = gtin if isinstance(gtin, str) and kb.gtin_check_digit_ok(gtin) else None
        sku = record.identifiers.sku
        sku = sku if isinstance(sku, str) and 1 <= len(sku) <= SKU_MAX else None
        variant = kb.build_variant_row(id=vid, product_id=pid, concentration=conc, size_ml=ml, gtin=gtin,
                                       sku=sku, updated_at=observed)
        if variant is None or not verdict.fresh:
            return product, variant, []
        offer = record.offer
        amount = Decimal(offer.amount)
        list_amount = Decimal(offer.list_amount) if offer.list_amount is not None else None
        if list_amount is not None and list_amount > amount:
            pairs = [("sale", amount), ("list", list_amount)]
        else:
            pairs = [("unknown", amount)]
        stock = rec.effective_stock(offer)
        in_stock = True if stock == "in_stock" else (False if stock == "out_of_stock" else None)
        url = kb.canonical_offer_url(record.source.url)
        offers = []
        for kind, value in pairs:
            built = kb.build_offer_row(variant_id=vid, merchant_id=row.get("host"), market=row.get("country"),
                                       amount=value, observed_currency=offer.currency,
                                       evidence_rung=IMPORT_RUNG, canonical_url=url, captured_at=observed,
                                       size_ml=ml, list_vs_sale=kind, in_stock=in_stock,
                                       first_seen=stamp, last_seen=stamp)
            if built is not None:
                offers.append(built)
        return product, variant, offers


class CategoryRegistry:
    """The registry the judge takes: the modules by name, and the category of a record."""

    def __init__(self, modules: Mapping[str, CategoryModule]) -> None:
        self.modules: Dict[str, Any] = dict(modules)

    def get(self, name: Any) -> Any:
        return self.modules.get(name) if isinstance(name, str) else None

    def category_of(self, record: Any) -> str:
        name = record.attributes.name
        if isinstance(name, str) and name:
            return name
        perfume = self.modules.get("perfume")
        if perfume is not None and perfume.signal(record):
            return "perfume"
        return "unknown"


REGISTRY: Dict[str, CategoryModule] = {
    "perfume": PerfumeModule(),
    "makeup": NotLiveModule("makeup", ("shade_code", "finish_text", "form_text")),
    "skincare": NotLiveModule("skincare", ("skin_type_text", "form_text", "spf")),
}
LIVE = tuple(n for n, m in REGISTRY.items() if m.live)
