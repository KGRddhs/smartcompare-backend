"""INC-X1 (spec version 4, ruling ORCH-DATA-B): the cache read's identity check and the whole request.

At main `_cache_price_identity_ok` judges a saved price's title against brand and name only, at the L1
read, the L2 read and the tier-3 guard, while selection and the cache write read the variant too. Two
switches, both default off and read per call:
  ENABLE_CACHE_READ_WHOLE_REQUEST (V): the ruling text is `_shopping_cache_key_or(brand, name, variant,
      today's text)` (the whole request) instead of today's "brand name".
  ENABLE_CACHE_READ_TEXT_DIFF_LOG (L): log only. When the two texts differ, the other verdict is
      computed (no counter, no refusal record, no rejected line) and ONE `[PRICE] cache_read_text_diff`
      line is written when the two verdicts differ.
Both off is main. The mixes of the two switches are written 00, 01, 10, 11 (V then L).

  test_red_*  fails at main 19229614 on an assertion, passes after the build.
  test_pin_*  passes at main and after the build.

The expectations are the literals of the plan MEASURED on main (S113, x1_plan.py): never recomputed here.
PLAN[mix][row] = (today ok, today reason, titles today's call notes, whole ok, whole reason, titles the
whole call notes).
"""
import ast
import contextlib
import hashlib
import inspect
import logging
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

os.environ.setdefault("OPENAI_API_KEY", "sk" + "-test-dummy")

from app.services import price_service as ps  # noqa: E402
from app.services import structured_comparison_service as scs  # noqa: E402

V_FLAG = "ENABLE_CACHE_READ_WHOLE_REQUEST"
L_FLAG = "ENABLE_CACHE_READ_TEXT_DIFF_LOG"
V_READER = "cache_read_whole_request_enabled"
L_READER = "cache_read_text_diff_log_enabled"
SCS_PATH = Path(__file__).resolve().parent.parent / "app" / "services" / "structured_comparison_service.py"

# The plan literals, MEASURED on main 19229614 (S113, x1_plan.py). Ported, never recomputed.
MIXES = {'prod': {'ENABLE_EXACT_PRICE_GATE': 'true',
          'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
          'ENABLE_LISTING_MATCH_GUARD': 'true'},
 'axes_off': {'ENABLE_EXACT_PRICE_GATE': 'true', 'ENABLE_LISTING_MATCH_GUARD': 'true'},
 'guard_off': {'ENABLE_EXACT_PRICE_GATE': 'true', 'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true'},
 'twin': {'ENABLE_EXACT_PRICE_GATE': 'true',
          'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
          'ENABLE_LISTING_MATCH_GUARD': 'true',
          'ENABLE_MATCH_TWIN_GUARDS': 'true'},
 'plain': {'ENABLE_EXACT_PRICE_GATE': 'true',
           'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
           'ENABLE_LISTING_MATCH_GUARD': 'true',
           'ENABLE_LISTING_MATCH_PLAIN_LINES': 'true'},
 'resolver': {'ENABLE_EXACT_PRICE_GATE': 'true',
              'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
              'ENABLE_LISTING_MATCH_GUARD': 'true',
              'ENABLE_PRODUCT_RESOLVER': 'true'},
 'p2': {'ENABLE_EXACT_PRICE_GATE': 'true',
        'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
        'ENABLE_LISTING_MATCH_GUARD': 'true',
        'ENABLE_PRICE_NOT_LOST': 'true'},
 'base_guards': {'ENABLE_EXACT_PRICE_GATE': 'true',
                 'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
                 'ENABLE_LISTING_MATCH_GUARD': 'true',
                 'ENABLE_MATCH_BASE_GUARDS': 'true'},
 'all': {'ENABLE_EXACT_PRICE_GATE': 'true',
         'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true',
         'ENABLE_LISTING_MATCH_GUARD': 'true',
         'ENABLE_MATCH_TWIN_GUARDS': 'true',
         'ENABLE_LISTING_MATCH_PLAIN_LINES': 'true',
         'ENABLE_PRICE_NOT_LOST': 'true',
         'ENABLE_MATCH_BASE_GUARDS': 'true',
         'ENABLE_PRODUCT_RESOLVER': 'true'},
 'gate_off': {'ENABLE_VARIANT_DESCRIPTOR_AXES': 'true', 'ENABLE_LISTING_MATCH_GUARD': 'true'}}
GATE_OFF = ('gate_off',)
ROWS = {'S1': ('Versace', 'Dylan Blue', 'EDP', 'VERSACE P/FEMME DYLAN BLUE EDP SP', 'fragrances'),
 'S2': ('Versace', 'Eros', 'Pour Femme EDP 100ml', 'VERSACE EROS POUR FEMME EDP SPRAY 100ML', 'fragrances'),
 'S3': ('Creed', 'Aventus', 'for Her 75ml', 'Creed Aventus for Her EDP 75ml', 'fragrances'),
 'S4': ('Dolce & Gabbana',
        'Light Blue',
        'Pour Homme EDT 125ml',
        'Dolce & Gabbana Light Blue Pour Homme EDT 125ml',
        'fragrances'),
 'S5': ('Dior', 'Sauvage', 'EDP 100ml', 'Dior Sauvage EDT 100ml', 'fragrances'),
 'S6': ('Dior', 'Sauvage', 'EDP 100ml', 'Dior Sauvage EDP 60ml', 'fragrances'),
 'S7': ('Samsung', 'Galaxy S24', '256GB', 'Samsung Galaxy S24 128GB Onyx Black', 'electronics'),
 'S8': ('Apple', 'iPhone 15', 'Pro Max 256GB', 'Apple iPhone 15 Pro Max 256 GB Blue Titanium', 'electronics'),
 'A1': ('Dior', 'Sauvage', 'EDP 100ml', 'Dior Sauvage Eau de Parfum 100ml', 'fragrances'),
 'A2': ('Samsung', 'Galaxy S24', '256GB', 'Samsung Galaxy S24 256GB Onyx Black', 'electronics'),
 'A3': ('Versace', 'Eros Pour Femme', 'EDP 100ml', 'VERSACE EROS POUR FEMME EDP SPRAY 100ML', 'fragrances'),
 'A4': ('Versace', 'Eros', None, 'Versace Eros EDT 100ml', 'fragrances'),
 'A5': ('Versace', 'Eros', '', 'Versace Eros EDT 100ml', 'fragrances'),
 'A7': ('Versace', 'Eros', '   ', 'Versace Eros EDT 100ml', 'fragrances'),
 'N1': ('Versace', 'Dylan Blue EDP', 'EDP', 'VERSACE P/FEMME DYLAN BLUE EDP SP', 'fragrances'),
 'N2': ('Apple',
        'iPhone 15 Pro Max 256GB',
        '256GB',
        'Apple iPhone 15 Pro Max 256 GB Blue Titanium',
        'electronics'),
 'M1': ('Versace', 'Dylan Blue', 100, 'VERSACE P/FEMME DYLAN BLUE EDP SP', 'fragrances'),
 'M2': ('Versace', 'Dylan Blue', ['EDP'], 'VERSACE P/FEMME DYLAN BLUE EDP SP', 'fragrances'),
 'M3': ('Versace', 'Dylan Blue', 0, 'VERSACE P/FEMME DYLAN BLUE EDP SP', 'fragrances'),
 'M5': ('Versace', None, 'EDP', 'VERSACE P/FEMME DYLAN BLUE EDP SP', 'fragrances'),
 'R1': ('Calvin Klein', 'Eternity', 'for Men EDT 100ml', 'Calvin Klein Eternity (W) EDT 100ml', 'fragrances'),
 'R4': ('Hugo Boss', 'Bottled', 'for Her EDP 50ml', 'Hugo Boss Bottled (M) EDP 50ml', 'fragrances'),
 'V1': ('Calvin Klein',
        'Eternity for Men',
        'and Women 100ml',
        'Calvin Klein Eternity (W) EDT 100ml',
        'fragrances'),
 'V3': ('Hugo Boss', 'Bottled for Her', 'and Him 50ml', 'Hugo Boss Bottled (M) EDP 50ml', 'fragrances'),
 'B1': ('Calvin Klein', 'Eternity for Men', 'EDT 100ml', 'Calvin Klein Eternity (W) EDT 100ml', 'fragrances')}
TEXTS = {'S1': ('Versace Dylan Blue', 'Versace Dylan Blue EDP'),
 'S2': ('Versace Eros', 'Versace Eros Pour Femme EDP 100ml'),
 'S3': ('Creed Aventus', 'Creed Aventus for Her 75ml'),
 'S4': ('Dolce & Gabbana Light Blue', 'Dolce & Gabbana Light Blue Pour Homme EDT 125ml'),
 'S5': ('Dior Sauvage', 'Dior Sauvage EDP 100ml'),
 'S6': ('Dior Sauvage', 'Dior Sauvage EDP 100ml'),
 'S7': ('Samsung Galaxy S24', 'Samsung Galaxy S24 256GB'),
 'S8': ('Apple iPhone 15', 'Apple iPhone 15 Pro Max 256GB'),
 'A1': ('Dior Sauvage', 'Dior Sauvage EDP 100ml'),
 'A2': ('Samsung Galaxy S24', 'Samsung Galaxy S24 256GB'),
 'A3': ('Versace Eros Pour Femme', 'Versace Eros Pour Femme EDP 100ml'),
 'A4': ('Versace Eros', 'Versace Eros'),
 'A5': ('Versace Eros', 'Versace Eros'),
 'A7': ('Versace Eros', 'Versace Eros'),
 'N1': ('Versace Dylan Blue EDP', 'Versace Dylan Blue EDP'),
 'N2': ('Apple iPhone 15 Pro Max 256GB', 'Apple iPhone 15 Pro Max 256GB'),
 'M1': ('Versace Dylan Blue', 'Versace Dylan Blue'),
 'M2': ('Versace Dylan Blue', 'Versace Dylan Blue'),
 'M3': ('Versace Dylan Blue', 'Versace Dylan Blue'),
 'M5': ('Versace None', 'Versace None'),
 'R1': ('Calvin Klein Eternity', 'Calvin Klein Eternity for Men EDT 100ml'),
 'R4': ('Hugo Boss Bottled', 'Hugo Boss Bottled for Her EDP 50ml'),
 'V1': ('Calvin Klein Eternity for Men', 'Calvin Klein Eternity for Men and Women 100ml'),
 'V3': ('Hugo Boss Bottled for Her', 'Hugo Boss Bottled for Her and Him 50ml'),
 'B1': ('Calvin Klein Eternity for Men', 'Calvin Klein Eternity for Men EDT 100ml')}
PLAN = {'prod': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
          'S2': (False, 'not_exact:gender', 0, True, None, 0),
          'S3': (False, 'not_exact:gender', 0, True, None, 0),
          'S4': (False, 'not_exact:gender', 0, True, None, 0),
          'S5': (True, None, 0, False, 'not_exact', 0),
          'S6': (True, None, 0, False, 'not_exact', 0),
          'S7': (True, None, 0, False, 'not_exact', 0),
          'S8': (False, 'not_exact', 0, True, None, 0),
          'A1': (True, None, 0, True, None, 0),
          'A2': (True, None, 0, True, None, 0),
          'A3': (True, None, 0, True, None, 0),
          'A4': (True, None, 0, True, None, 0),
          'A5': (True, None, 0, True, None, 0),
          'A7': (True, None, 0, True, None, 0),
          'N1': (True, None, 0, True, None, 0),
          'N2': (True, None, 0, True, None, 0),
          'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
          'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
          'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
          'M5': (True, None, 0, True, None, 0),
          'R1': (True, None, 0, True, None, 0),
          'R4': (True, None, 0, True, None, 0),
          'V1': (True, None, 0, True, None, 0),
          'V3': (True, None, 0, True, None, 0),
          'B1': (True, None, 0, True, None, 0)},
 'axes_off': {'S1': (True, None, 0, True, None, 0),
              'S2': (True, None, 0, True, None, 0),
              'S3': (True, None, 0, True, None, 0),
              'S4': (True, None, 0, True, None, 0),
              'S5': (True, None, 0, False, 'not_exact', 0),
              'S6': (True, None, 0, False, 'not_exact', 0),
              'S7': (True, None, 0, False, 'not_exact', 0),
              'S8': (False, 'not_exact', 0, True, None, 0),
              'A1': (True, None, 0, True, None, 0),
              'A2': (True, None, 0, True, None, 0),
              'A3': (True, None, 0, True, None, 0),
              'A4': (True, None, 0, True, None, 0),
              'A5': (True, None, 0, True, None, 0),
              'A7': (True, None, 0, True, None, 0),
              'N1': (True, None, 0, True, None, 0),
              'N2': (True, None, 0, True, None, 0),
              'M1': (True, None, 0, True, None, 0),
              'M2': (True, None, 0, True, None, 0),
              'M3': (True, None, 0, True, None, 0),
              'M5': (True, None, 0, True, None, 0),
              'R1': (True, None, 0, True, None, 0),
              'R4': (True, None, 0, True, None, 0),
              'V1': (True, None, 0, True, None, 0),
              'V3': (True, None, 0, True, None, 0),
              'B1': (True, None, 0, True, None, 0)},
 'guard_off': {'S1': (True, None, 0, True, None, 0),
               'S2': (True, None, 0, True, None, 0),
               'S3': (True, None, 0, True, None, 0),
               'S4': (True, None, 0, True, None, 0),
               'S5': (True, None, 0, False, 'not_exact', 0),
               'S6': (True, None, 0, False, 'not_exact', 0),
               'S7': (True, None, 0, False, 'not_exact', 0),
               'S8': (False, 'not_exact', 0, True, None, 0),
               'A1': (True, None, 0, True, None, 0),
               'A2': (True, None, 0, True, None, 0),
               'A3': (True, None, 0, True, None, 0),
               'A4': (True, None, 0, True, None, 0),
               'A5': (True, None, 0, True, None, 0),
               'A7': (True, None, 0, True, None, 0),
               'N1': (True, None, 0, True, None, 0),
               'N2': (True, None, 0, True, None, 0),
               'M1': (True, None, 0, True, None, 0),
               'M2': (True, None, 0, True, None, 0),
               'M3': (True, None, 0, True, None, 0),
               'M5': (True, None, 0, True, None, 0),
               'R1': (True, None, 0, True, None, 0),
               'R4': (True, None, 0, True, None, 0),
               'V1': (True, None, 0, True, None, 0),
               'V3': (True, None, 0, True, None, 0),
               'B1': (True, None, 0, True, None, 0)},
 'twin': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
          'S2': (False, 'not_exact:gender', 0, True, None, 0),
          'S3': (False, 'not_exact:gender', 0, True, None, 0),
          'S4': (False, 'not_exact:gender', 0, True, None, 0),
          'S5': (True, None, 0, False, 'not_exact', 0),
          'S6': (True, None, 0, False, 'not_exact', 0),
          'S7': (True, None, 0, False, 'not_exact', 0),
          'S8': (False, 'not_exact', 0, True, None, 0),
          'A1': (True, None, 0, True, None, 0),
          'A2': (True, None, 0, True, None, 0),
          'A3': (True, None, 0, True, None, 0),
          'A4': (True, None, 0, True, None, 0),
          'A5': (True, None, 0, True, None, 0),
          'A7': (True, None, 0, True, None, 0),
          'N1': (True, None, 0, True, None, 0),
          'N2': (True, None, 0, True, None, 0),
          'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
          'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
          'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
          'M5': (True, None, 0, True, None, 0),
          'R1': (True, None, 0, False, 'not_exact:gender', 1),
          'R4': (True, None, 0, False, 'not_exact:gender', 1),
          'V1': (False, 'not_exact:gender', 1, True, None, 0),
          'V3': (False, 'not_exact:gender', 1, True, None, 0),
          'B1': (False, 'not_exact:gender', 1, False, 'not_exact:gender', 1)},
 'plain': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
           'S2': (False, 'not_exact:gender', 0, True, None, 0),
           'S3': (False, 'not_exact:gender', 0, True, None, 0),
           'S4': (False, 'not_exact:gender', 0, True, None, 0),
           'S5': (True, None, 0, False, 'not_exact', 0),
           'S6': (True, None, 0, False, 'not_exact', 0),
           'S7': (True, None, 0, False, 'not_exact', 0),
           'S8': (False, 'not_exact', 0, True, None, 0),
           'A1': (True, None, 0, True, None, 0),
           'A2': (True, None, 0, True, None, 0),
           'A3': (True, None, 0, True, None, 0),
           'A4': (True, None, 0, True, None, 0),
           'A5': (True, None, 0, True, None, 0),
           'A7': (True, None, 0, True, None, 0),
           'N1': (True, None, 0, True, None, 0),
           'N2': (True, None, 0, True, None, 0),
           'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
           'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
           'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
           'M5': (True, None, 0, True, None, 0),
           'R1': (True, None, 0, True, None, 0),
           'R4': (True, None, 0, True, None, 0),
           'V1': (True, None, 0, True, None, 0),
           'V3': (True, None, 0, True, None, 0),
           'B1': (True, None, 0, True, None, 0)},
 'resolver': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
              'S2': (False, 'not_exact:gender', 0, True, None, 0),
              'S3': (False, 'not_exact:gender', 0, True, None, 0),
              'S4': (False, 'not_exact:gender', 0, True, None, 0),
              'S5': (True, None, 0, False, 'not_exact', 0),
              'S6': (True, None, 0, False, 'not_exact', 0),
              'S7': (True, None, 0, False, 'not_exact', 0),
              'S8': (False, 'not_exact', 0, True, None, 0),
              'A1': (True, None, 0, True, None, 0),
              'A2': (True, None, 0, True, None, 0),
              'A3': (True, None, 0, True, None, 0),
              'A4': (True, None, 0, True, None, 0),
              'A5': (True, None, 0, True, None, 0),
              'A7': (True, None, 0, True, None, 0),
              'N1': (True, None, 0, True, None, 0),
              'N2': (True, None, 0, True, None, 0),
              'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
              'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
              'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
              'M5': (True, None, 0, True, None, 0),
              'R1': (True, None, 0, True, None, 0),
              'R4': (True, None, 0, True, None, 0),
              'V1': (True, None, 0, True, None, 0),
              'V3': (True, None, 0, True, None, 0),
              'B1': (True, None, 0, True, None, 0)},
 'p2': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
        'S2': (False, 'not_exact:gender', 0, True, None, 0),
        'S3': (False, 'not_exact:gender', 0, True, None, 0),
        'S4': (False, 'not_exact:gender', 0, True, None, 0),
        'S5': (True, None, 0, False, 'not_exact', 0),
        'S6': (True, None, 0, False, 'not_exact', 0),
        'S7': (True, None, 0, False, 'not_exact', 0),
        'S8': (False, 'not_exact', 0, True, None, 0),
        'A1': (True, None, 0, True, None, 0),
        'A2': (True, None, 0, True, None, 0),
        'A3': (True, None, 0, True, None, 0),
        'A4': (True, None, 0, True, None, 0),
        'A5': (True, None, 0, True, None, 0),
        'A7': (True, None, 0, True, None, 0),
        'N1': (True, None, 0, True, None, 0),
        'N2': (True, None, 0, True, None, 0),
        'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
        'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
        'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
        'M5': (True, None, 0, True, None, 0),
        'R1': (True, None, 0, True, None, 0),
        'R4': (True, None, 0, True, None, 0),
        'V1': (True, None, 0, True, None, 0),
        'V3': (True, None, 0, True, None, 0),
        'B1': (True, None, 0, True, None, 0)},
 'base_guards': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
                 'S2': (False, 'not_exact:gender', 0, True, None, 0),
                 'S3': (False, 'not_exact:gender', 0, True, None, 0),
                 'S4': (False, 'not_exact:gender', 0, True, None, 0),
                 'S5': (True, None, 0, False, 'not_exact', 0),
                 'S6': (True, None, 0, False, 'not_exact', 0),
                 'S7': (True, None, 0, False, 'not_exact', 0),
                 'S8': (False, 'not_exact', 0, True, None, 0),
                 'A1': (True, None, 0, True, None, 0),
                 'A2': (True, None, 0, True, None, 0),
                 'A3': (True, None, 0, True, None, 0),
                 'A4': (True, None, 0, True, None, 0),
                 'A5': (True, None, 0, True, None, 0),
                 'A7': (True, None, 0, True, None, 0),
                 'N1': (True, None, 0, True, None, 0),
                 'N2': (True, None, 0, True, None, 0),
                 'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
                 'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
                 'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
                 'M5': (True, None, 0, True, None, 0),
                 'R1': (True, None, 0, True, None, 0),
                 'R4': (True, None, 0, True, None, 0),
                 'V1': (True, None, 0, True, None, 0),
                 'V3': (True, None, 0, True, None, 0),
                 'B1': (True, None, 0, True, None, 0)},
 'all': {'S1': (False, 'not_exact:gender', 0, True, None, 0),
         'S2': (False, 'not_exact:gender', 0, True, None, 0),
         'S3': (False, 'not_exact:gender', 0, True, None, 0),
         'S4': (False, 'not_exact:gender', 0, True, None, 0),
         'S5': (True, None, 0, False, 'not_exact', 0),
         'S6': (True, None, 0, False, 'not_exact', 0),
         'S7': (True, None, 0, False, 'not_exact', 0),
         'S8': (False, 'not_exact', 0, True, None, 0),
         'A1': (True, None, 0, True, None, 0),
         'A2': (True, None, 0, True, None, 0),
         'A3': (True, None, 0, True, None, 0),
         'A4': (True, None, 0, True, None, 0),
         'A5': (True, None, 0, True, None, 0),
         'A7': (True, None, 0, True, None, 0),
         'N1': (True, None, 0, True, None, 0),
         'N2': (True, None, 0, True, None, 0),
         'M1': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
         'M2': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
         'M3': (False, 'not_exact:gender', 0, False, 'not_exact:gender', 0),
         'M5': (True, None, 0, True, None, 0),
         'R1': (True, None, 0, False, 'not_exact:gender', 1),
         'R4': (True, None, 0, False, 'not_exact:gender', 1),
         'V1': (False, 'not_exact:gender', 1, True, None, 0),
         'V3': (False, 'not_exact:gender', 1, True, None, 0),
         'B1': (False, 'not_exact:gender', 1, False, 'not_exact:gender', 1)},
 'gate_off': {'S1': (True, None, 0, True, None, 0),
              'S2': (True, None, 0, True, None, 0),
              'S3': (True, None, 0, True, None, 0),
              'S4': (True, None, 0, True, None, 0),
              'S5': (True, None, 0, True, None, 0),
              'S6': (True, None, 0, True, None, 0),
              'S7': (True, None, 0, True, None, 0),
              'S8': (True, None, 0, True, None, 0),
              'A1': (True, None, 0, True, None, 0),
              'A2': (True, None, 0, True, None, 0),
              'A3': (True, None, 0, True, None, 0),
              'A4': (True, None, 0, True, None, 0),
              'A5': (True, None, 0, True, None, 0),
              'A7': (True, None, 0, True, None, 0),
              'N1': (True, None, 0, True, None, 0),
              'N2': (True, None, 0, True, None, 0),
              'M1': (True, None, 0, True, None, 0),
              'M2': (True, None, 0, True, None, 0),
              'M3': (True, None, 0, True, None, 0),
              'M5': (True, None, 0, True, None, 0),
              'R1': (True, None, 0, True, None, 0),
              'R4': (True, None, 0, True, None, 0),
              'V1': (True, None, 0, True, None, 0),
              'V3': (True, None, 0, True, None, 0),
              'B1': (True, None, 0, True, None, 0)}}

S_ROWS = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"]
C_ROWS = ["A1", "A2", "A3", "A4", "A5", "A7", "N1", "N2", "M1", "M2", "M3", "M5"]
FOUR = {"00": (None, None), "01": (None, "true"), "10": ("true", None), "11": ("true", "true")}
FOUR_IDS = ["00", "01", "10", "11"]
OFF_SPELLINGS = [None, "false", " FALSE ", "0", "garbage"]
OFF_IDS = ["unset", "false", "padFALSE", "zero", "garbage"]
ON_SPELLINGS = ["true", " TRUE ", "1", "yes", "on"]
OTHER_MIXES = ["axes_off", "guard_off", "twin", "plain", "resolver", "p2", "base_guards", "all", "gate_off"]
LINE_MIXES = [m for m in OTHER_MIXES if m not in GATE_OFF]
DIFF = "[PRICE] cache_read_text_diff "
REJ = "[PRICE] cache_read_rejected ("
DIFF_FMT = ("[PRICE] cache_read_text_diff ruled=%s site=%s keyhash=%s cat=%s today_ok=%s today_reason=%s "
            "whole_ok=%s whole_reason=%s today=%r whole=%r title=%r")
REGION = "bahrain"
URL = "https://shop.example.bh/products/item-1"
RETAILER = "Shop Example"
ESTIMATE = {"amount": 70.0, "currency": "BHD", "source_method": "estimated"}
NEG = {"amount": 99.0, "currency": "BHD", "source_method": "estimated", "estimated": True}
LONG_VARIANT = "EDP 100ml " + "x" * 1990
ODD_VARIANT = 'EDP 100ml' + chr(10) + '"Intense"'


def _differs(mix, row):
    p = PLAN[mix][row]
    return p[0] != p[3]


def _t(mix, row):
    return PLAN[mix][row][0]


def _x(mix, row):
    return PLAN[mix][row][3]


DIFF_CELLS = [(m, r) for m in OTHER_MIXES for r in S_ROWS if _differs(m, r)]
SAME_CELLS = [(m, r) for m in OTHER_MIXES for r in S_ROWS if not _differs(m, r)]


@pytest.fixture(autouse=True)
def _env(monkeypatch, caplog):
    import app.main  # noqa: F401  (FIRST: the dotenv-override hazard)

    names = {"WARMER_CONTEXT", "PRICE_CACHE_BUST", "ENABLE_GENUINE_PRICE_PRIORITY", "ENABLE_MATCH_FOLD",
             "ENABLE_DATA_GUARDS_V2", "ENABLE_GENUINE_PRICE_CLOBBER_GUARD", "ENABLE_PRICE_TITLE_PERSIST",
             V_FLAG, L_FLAG}
    for mix in MIXES.values():
        names.update(mix)
    for name in sorted(names):
        monkeypatch.delenv(name, raising=False)
    caplog.set_level(logging.INFO, logger=scs.logger.name)
    ps._extract_variant_descriptor_cached.cache_clear()
    ps._M1CR_REFUSALS.set(None)
    yield
    ps._extract_variant_descriptor_cached.cache_clear()
    ps._M1CR_REFUSALS.set(None)


def _set(monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)


def _mix(monkeypatch, name, v=None, l=None):
    for flag in MIXES[name]:
        monkeypatch.setenv(flag, "true")
    if name in GATE_OFF:
        monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "false")
    _set(monkeypatch, V_FLAG, v)
    _set(monkeypatch, L_FLAG, l)


def _mix4(monkeypatch, name, code):
    v, l = FOUR[code]
    _mix(monkeypatch, name, v, l)


def _entry(title, **extra):
    e = {"amount": 30.0, "currency": "BHD", "title": title, "url": URL, "retailer": RETAILER,
         "in_stock": True, "source_method": "page_scrape", "estimated": False}
    e.update(extra)
    return e


def _slot(row):
    brand, name, variant, _title, cat = ROWS[row]
    return scs.build_size_aware_price_cache_key(brand, name, variant, REGION, TEXTS[row][1] + " price",
                                                category=cat)


def _kh(slot):
    return hashlib.sha256(slot.encode("utf-8")).hexdigest()[:12]


def _read(entry, brand, name, cat, variant, site=None, slot=None):
    """The new keywords only when the function has them; at main the four-argument form (main's verdict
    IS the verdict with both switches off)."""
    fn = scs._cache_price_identity_ok
    if "variant" in inspect.signature(fn).parameters:
        return fn(entry, brand, name, cat, variant=variant, site=site, cache_key=slot)
    return fn(entry, brand, name, cat)


def _read_row(row, site=None, slot=None, variant=None, use_variant=False):
    brand, name, var, title, cat = ROWS[row]
    return _read(_entry(title), brand, name, cat, variant if use_variant else var, site=site, slot=slot)


class _Rec:
    """Wraps ps.backstop_identity_verdict (the function imports it at each call) and keeps its texts."""

    def __init__(self, monkeypatch, raise_on=None):
        self.texts = []
        orig = ps.backstop_identity_verdict

        def _wrapped(query_name, candidate_title, category, *a, **k):
            self.texts.append(query_name)
            if raise_on is not None and len(self.texts) == raise_on:
                raise RuntimeError("x1 recorder fault")
            return orig(query_name, candidate_title, category, *a, **k)

        monkeypatch.setattr(ps, "backstop_identity_verdict", _wrapped)


@contextlib.contextmanager
def _record():
    rec = []
    token = ps._M1CR_REFUSALS.set(rec)
    try:
        yield rec
    finally:
        ps._M1CR_REFUSALS.reset(token)


def _msgs(caplog, prefix):
    return [r.getMessage() for r in caplog.records
            if r.name == scs.logger.name and r.getMessage().startswith(prefix)]


def _diff(caplog):
    return _msgs(caplog, DIFF)


def _rej(caplog):
    return _msgs(caplog, REJ)


def _want_line(mix, row, ruled, site, slot):
    p = PLAN[mix][row]
    today, whole = TEXTS[row]
    cat = ROWS[row][4]
    title = ROWS[row][3]
    return DIFF_FMT % (ruled, site or "-", _kh(slot) if slot else "-", cat, p[0], p[1] or "-", p[3],
                       p[4] or "-", today[:512], whole[:512], title[:512])


# ---------------------------------------------------------------------------
# A. The verdict (mix prod, rows S1 to S8)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("l", [None, "true"], ids=["Loff", "Lon"])
@pytest.mark.parametrize("row", S_ROWS)
def test_red_a_whole_text_rules_with_v_on(monkeypatch, row, l):
    _mix(monkeypatch, "prod", "true", l)
    rec = _Rec(monkeypatch)
    assert _read_row(row) == _x("prod", row)
    assert rec.texts and rec.texts[0] == TEXTS[row][1]


@pytest.mark.parametrize("l", [None, "true"], ids=["Loff", "Lon"])
@pytest.mark.parametrize("row", S_ROWS)
def test_pin_a_today_rules_with_v_off(monkeypatch, row, l):
    _mix(monkeypatch, "prod", None, l)
    assert _read_row(row) == _t("prod", row)


# ---------------------------------------------------------------------------
# B. Off spellings
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_b_v_off_spellings(monkeypatch, value):
    _mix(monkeypatch, "prod", value, None)
    for row in S_ROWS:
        assert _read_row(row) == _t("prod", row), row


@pytest.mark.parametrize("value", OFF_SPELLINGS, ids=OFF_IDS)
def test_pin_b_l_off_spellings(monkeypatch, caplog, value):
    _mix(monkeypatch, "prod", None, value)
    rec = _Rec(monkeypatch)
    for i, row in enumerate(S_ROWS):
        assert _read_row(row) == _t("prod", row), row
        assert len(rec.texts) == i + 1, row
    assert _diff(caplog) == []


# ---------------------------------------------------------------------------
# C. One verdict (mix prod; the texts agree or are equal)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("code", FOUR_IDS)
@pytest.mark.parametrize("row", C_ROWS)
def test_pin_c_one_verdict(monkeypatch, caplog, row, code):
    _mix4(monkeypatch, "prod", code)
    rec = _Rec(monkeypatch)
    assert _t("prod", row) == _x("prod", row)
    assert _read_row(row) == _t("prod", row)
    assert _diff(caplog) == []
    if not (row in ("A1", "A2", "A3") and FOUR[code][1]):
        assert len(rec.texts) == 1


# ---------------------------------------------------------------------------
# D. The line (mix prod, rows S1 to S8)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("code", ["01", "11"])
@pytest.mark.parametrize("row", S_ROWS)
def test_red_d_one_diff_line_with_every_field(monkeypatch, caplog, row, code):
    _mix4(monkeypatch, "prod", code)
    rec = _Rec(monkeypatch)
    slot = _slot(row)
    got = _read_row(row, site="l1", slot=slot)
    lines = _diff(caplog)
    assert len(lines) == 1
    ruled = "whole" if code == "11" else "today"
    assert lines[0] == _want_line("prod", row, ruled, "l1", slot)
    assert got == (_x("prod", row) if code == "11" else _t("prod", row))
    assert len(rec.texts) == 2


@pytest.mark.parametrize("code", ["00", "10"])
@pytest.mark.parametrize("row", S_ROWS)
def test_pin_d_no_line_with_l_off(monkeypatch, caplog, row, code):
    _mix4(monkeypatch, "prod", code)
    rec = _Rec(monkeypatch)
    _read_row(row, site="l1", slot=_slot(row))
    assert _diff(caplog) == []
    assert len(rec.texts) == 1


# ---------------------------------------------------------------------------
# E. The other mixes (rows S1 to S8)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mix,row", DIFF_CELLS, ids=["%s-%s" % c for c in DIFF_CELLS])
def test_red_e_whole_rules_in_every_mix(monkeypatch, mix, row):
    _mix(monkeypatch, mix, "true", None)
    assert _read_row(row) == _x(mix, row)


@pytest.mark.parametrize("mix,row", SAME_CELLS, ids=["%s-%s" % c for c in SAME_CELLS])
def test_pin_e_same_verdict_cells(monkeypatch, mix, row):
    _mix(monkeypatch, mix, "true", None)
    assert _read_row(row) == _t(mix, row)


@pytest.mark.parametrize("mix", OTHER_MIXES)
def test_pin_e_v_off_is_today(monkeypatch, mix):
    _mix(monkeypatch, mix, None, None)
    for row in S_ROWS:
        assert _read_row(row) == _t(mix, row), row


@pytest.mark.parametrize("v", [None, "true"], ids=["Voff", "Von"])
@pytest.mark.parametrize("mix", LINE_MIXES)
def test_red_e_line_count_per_mix(monkeypatch, caplog, mix, v):
    _mix(monkeypatch, mix, v, "true")
    want = sum(1 for row in S_ROWS if _differs(mix, row))
    for row in S_ROWS:
        _read_row(row)
    lines = _diff(caplog)
    assert len(lines) == want
    ruled = "whole" if v else "today"
    for line in lines:
        assert (" ruled=%s " % ruled) in line


@pytest.mark.parametrize("v", [None, "true"], ids=["Voff", "Von"])
def test_pin_e_gate_off_no_line_no_backstop(monkeypatch, caplog, v):
    _mix(monkeypatch, "gate_off", v, "true")
    rec = _Rec(monkeypatch)
    for row in S_ROWS:
        assert _read_row(row) is True, row
    assert _diff(caplog) == []
    assert rec.texts == []


# ---------------------------------------------------------------------------
# F. No trace of the verdict that does not rule (mix twin; a record bound)
# ---------------------------------------------------------------------------

def _twin_read(monkeypatch, row, code, raise_on=None):
    _mix4(monkeypatch, "twin", code)
    rec = _Rec(monkeypatch, raise_on=raise_on)
    before = scs._CACHE_READ_REJECTED_COUNT
    with _record() as record:
        got = _read_row(row)
        same = ps._M1CR_REFUSALS.get() is record
        notes = list(record)
    return got, same, notes, scs._CACHE_READ_REJECTED_COUNT - before, rec


@pytest.mark.parametrize("row", ["R1", "R4"])
def test_red_f_today_rules_whole_refusal_leaves_no_trace(monkeypatch, caplog, row):
    got, same, notes, moved, _rec = _twin_read(monkeypatch, row, "01")
    assert got == True  # noqa: E712
    assert same and notes == []
    assert moved == 0
    assert _rej(caplog) == []
    lines = _diff(caplog)
    assert len(lines) == 1
    assert " ruled=today " in lines[0]
    assert " whole_ok=False whole_reason=not_exact:gender " in lines[0]


@pytest.mark.parametrize("row", ["V1", "V3"])
def test_red_f_whole_rules_today_refusal_leaves_no_trace(monkeypatch, caplog, row):
    got, same, notes, moved, _rec = _twin_read(monkeypatch, row, "11")
    assert got == True  # noqa: E712
    assert same and notes == []
    assert moved == 0
    assert _rej(caplog) == []
    lines = _diff(caplog)
    assert len(lines) == 1
    assert " ruled=whole " in lines[0]


@pytest.mark.parametrize("code", ["10", "11"])
@pytest.mark.parametrize("row", ["R1", "R4"])
def test_red_f_whole_refusal_rules_and_is_recorded_once(monkeypatch, caplog, row, code):
    got, same, notes, moved, _rec = _twin_read(monkeypatch, row, code)
    title = ROWS[row][3]
    assert got == False  # noqa: E712
    assert same and notes == [title]
    assert moved == 1
    rej = _rej(caplog)
    assert len(rej) == 1
    assert ("query=%r " % TEXTS[row][1]) in rej[0]
    lines = _diff(caplog)
    if code == "11":
        assert len(lines) == 1
        assert " ruled=whole " in lines[0] and " today_ok=True " in lines[0]
    else:
        assert lines == []


@pytest.mark.parametrize("row", ["V1", "V3"])
def test_pin_f_today_refusal_both_off(monkeypatch, caplog, row):
    got, same, notes, moved, _rec = _twin_read(monkeypatch, row, "00")
    assert got == False  # noqa: E712
    assert same and notes == [ROWS[row][3]]
    assert moved == 1
    assert len(_rej(caplog)) == 1
    assert _diff(caplog) == []


@pytest.mark.parametrize("row", ["V1", "V3"])
def test_red_f_today_refusal_with_the_line(monkeypatch, caplog, row):
    got, same, notes, moved, _rec = _twin_read(monkeypatch, row, "01")
    assert got == False  # noqa: E712
    assert same and notes == [ROWS[row][3]]
    assert moved == 1
    assert len(_rej(caplog)) == 1
    lines = _diff(caplog)
    assert len(lines) == 1
    assert " ruled=today " in lines[0]


@pytest.mark.parametrize("code", FOUR_IDS)
def test_pin_f_both_refuse_recorded_once(monkeypatch, caplog, code):
    got, same, notes, moved, _rec = _twin_read(monkeypatch, "B1", code)
    assert got == False  # noqa: E712
    assert same and notes == [ROWS["B1"][3]]
    assert moved == 1
    assert len(_rej(caplog)) == 1
    assert _diff(caplog) == []


def test_red_f_record_comes_back_when_the_other_verdict_raises(monkeypatch, caplog):
    got, same, notes, moved, rec = _twin_read(monkeypatch, "R1", "01", raise_on=2)
    assert got == True  # noqa: E712
    assert _diff(caplog) == []
    assert same and notes == []
    assert moved == 0
    assert len(rec.texts) == 2


def _faulty_line_writer(monkeypatch):
    orig = scs.logger.info

    def _info(msg, *a, **k):
        if "cache_read_text_diff" in str(msg):
            raise RuntimeError("x1 line fault")
        return orig(msg, *a, **k)

    monkeypatch.setattr(scs.logger, "info", _info)


def test_pin_f_line_fault_keeps_today(monkeypatch):
    _mix4(monkeypatch, "prod", "01")
    _faulty_line_writer(monkeypatch)
    assert _read_row("S1") == _t("prod", "S1")


def test_red_f_line_fault_keeps_whole(monkeypatch):
    _mix4(monkeypatch, "prod", "11")
    _faulty_line_writer(monkeypatch)
    assert _read_row("S1") == _x("prod", "S1")


def test_pin_f_no_record_bound(monkeypatch):
    for code in FOUR_IDS:
        _mix4(monkeypatch, "prod", code)
        for row in ("R1", "V1"):
            assert ps._M1CR_REFUSALS.get() is None
            assert _read_row(row) == _t("prod", row) == _x("prod", row), (code, row)
            assert ps._M1CR_REFUSALS.get() is None


# ---------------------------------------------------------------------------
# G. The callers and the signature
# ---------------------------------------------------------------------------

SITES = {"l1": ("_get_price", "cached"), "l2": ("_get_price", "db_price"),
         "tier3": ("_persist_tier3_estimate", "existing")}


def _identity_calls(fn_name):
    tree = ast.parse(SCS_PATH.read_text(encoding="utf-8"))
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "StructuredComparisonService"]
    assert len(classes) == 1
    fns = [n for n in classes[0].body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
           and n.name == fn_name]
    assert len(fns) == 1
    return [n for n in ast.walk(fns[0]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "_cache_price_identity_ok"]


@pytest.mark.parametrize("site", ["l1", "l2", "tier3"])
def test_red_g_caller_passes_the_three_keywords(site):
    fn_name, first = SITES[site]
    calls = [c for c in _identity_calls(fn_name)
             if c.args and isinstance(c.args[0], ast.Name) and c.args[0].id == first]
    assert len(calls) == 1
    kws = {k.arg: k.value for k in calls[0].keywords}
    assert isinstance(kws.get("variant"), ast.Name) and kws["variant"].id == "variant"
    assert isinstance(kws.get("site"), ast.Constant) and kws["site"].value == site
    assert isinstance(kws.get("cache_key"), ast.Name) and kws["cache_key"].id == "cache_key"


def test_red_g_signature_has_the_keyword_only_three():
    params = inspect.signature(scs._cache_price_identity_ok).parameters
    for name in ("variant", "site", "cache_key"):
        assert name in params, name
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name
        assert params[name].default is None, name


@pytest.mark.parametrize("reader,flag", [(V_READER, V_FLAG), (L_READER, L_FLAG)], ids=["V", "L"])
def test_red_g_reader_reads_its_switch_per_call(monkeypatch, reader, flag):
    fn = getattr(scs, reader, None)
    assert fn is not None, reader
    for value in OFF_SPELLINGS:
        _set(monkeypatch, flag, value)
        assert fn() is False, value
    for value in ON_SPELLINGS:
        _set(monkeypatch, flag, value)
        assert fn() is True, value


def test_pin_g_leading_parameters_and_the_four_argument_call():
    params = list(inspect.signature(scs._cache_price_identity_ok).parameters)
    assert params[:4] == ["cached", "brand", "name", "category"]
    assert scs._cache_price_identity_ok({"amount": 1.0}, "Dior", "Sauvage", "fragrances") is True


# ---------------------------------------------------------------------------
# H. _get_price (every lookup stubbed; a negative-cache entry ends the miss path before the cascade)
# ---------------------------------------------------------------------------

def _h(monkeypatch, row, l1=None, l2=None):
    slot = _slot(row)
    st = {"slot": slot, "sets": []}
    monkeypatch.setattr(scs, "get_cached", lambda k: dict(l1) if (l1 is not None and k == slot) else None)
    monkeypatch.setattr(scs, "set_cached", lambda k, v, t: st["sets"].append((k, v, t)) or True)
    monkeypatch.setattr(scs, "set_negative_cache", lambda k, v, t: True)
    monkeypatch.setattr(scs, "delete_cached", lambda k: True)
    st["neg"] = []
    monkeypatch.setattr(scs, "get_negative_cache", lambda k: st["neg"].append(k) or dict(NEG))
    st["l2"] = AsyncMock(side_effect=lambda k, r: dict(l2) if (l2 is not None and k == slot) else None)
    monkeypatch.setattr("app.services.product_data_service.get_cached_price", st["l2"])
    for fn in ("get_algolia_sources_for_category", "get_unbxd_sources_for_category",
               "get_shopify_sources_for_category", "get_noon_sources_for_category"):
        monkeypatch.setattr(scs, fn, lambda cat: [])
    st["search"] = AsyncMock(return_value={"shopping": [], "organic": [], "shopping_region": "bh"})
    monkeypatch.setattr(scs, "search_product_prices", st["search"])
    monkeypatch.setattr(scs, "get_official_domain", lambda *a, **kw: None)
    monkeypatch.setattr(scs, "fetch_shopify_price", AsyncMock(return_value=None))
    monkeypatch.setattr(scs, "search_web", AsyncMock(return_value={"organic": []}))
    st["fan"] = AsyncMock(return_value={"best": None})
    monkeypatch.setattr(scs, "fan_out_price_lookup", st["fan"])
    monkeypatch.setattr(scs, "search_price_organic", AsyncMock(return_value={"organic": [], "knowledge_graph": None}))
    monkeypatch.setattr(scs, "extract_price", AsyncMock(return_value=(None, {})))
    st["training"] = AsyncMock(return_value=({"amount": 290.0, "currency": "BHD"}, {}))
    monkeypatch.setattr(scs, "extract_price_from_training_data", st["training"])
    svc = scs.get_comparison_service()
    monkeypatch.setattr(svc, "_save_price_to_db", lambda *a, **k: None)
    st["svc"] = svc
    return st


async def _h_run(st, row):
    brand, name, variant, _title, cat = ROWS[row]
    return await st["svc"]._get_price(brand=brand, name=name, variant=variant, region=REGION,
                                      search_query=TEXTS[row][1] + " price", nocache=False, category=cat)


def _no_live_lookup(st):
    return (st["search"].await_count == 0 and st["fan"].await_count == 0
            and st["training"].await_count == 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("row", ["S1", "S8"])
async def test_red_h_l1_serves_a_right_entry(monkeypatch, row):
    _mix(monkeypatch, "prod", "true", None)
    title = ROWS[row][3]
    st = _h(monkeypatch, row, l1=_entry(title))
    got = await _h_run(st, row)
    assert (got or {}).get("title") == title
    assert (got or {}).get("_cached") is True
    assert st["search"].await_count == 0
    assert st["l2"].await_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("persist", [None, "true"], ids=["persist_unset", "persist_on"])
async def test_red_h_l2_serves_a_right_entry(monkeypatch, persist):
    _mix(monkeypatch, "prod", "true", None)
    _set(monkeypatch, "ENABLE_PRICE_TITLE_PERSIST", persist)
    title = ROWS["S1"][3]
    st = _h(monkeypatch, "S1", l2=_entry(title))
    got = await _h_run(st, "S1")
    assert (got or {}).get("title") == title
    assert (got or {}).get("_cache_source") == "db"
    assert _no_live_lookup(st)
    assert st["neg"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("row", ["S5", "S7"])
async def test_red_h_l1_refuses_a_wrong_entry(monkeypatch, row):
    _mix(monkeypatch, "prod", "true", None)
    title = ROWS[row][3]
    st = _h(monkeypatch, row, l1=_entry(title))
    got = await _h_run(st, row)
    assert (got or {}).get("title") != title
    assert (got or {}).get("_cache_source") == "negative"
    assert st["l2"].await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("row", ["S1", "S5"])
async def test_pin_h_v_off_is_main(monkeypatch, row):
    _mix(monkeypatch, "prod", None, None)
    title = ROWS[row][3]
    st = _h(monkeypatch, row, l1=_entry(title))
    got = await _h_run(st, row)
    if row == "S1":
        assert (got or {}).get("title") != title
        assert st["l2"].await_count == 1
    else:
        assert (got or {}).get("title") == title
        assert st["l2"].await_count == 0
    assert _no_live_lookup(st)


@pytest.mark.asyncio
@pytest.mark.parametrize("v", [None, "true"], ids=["Voff", "Von"])
async def test_pin_h_titleless_l2_row_is_served(monkeypatch, v):
    _mix(monkeypatch, "prod", v, None)
    row_l2 = _entry(None)
    row_l2.pop("title")
    st = _h(monkeypatch, "S5", l2=row_l2)
    got = await _h_run(st, "S5")
    assert (got or {}).get("url") == URL
    assert (got or {}).get("_cache_source") == "db"
    assert _no_live_lookup(st)


@pytest.mark.asyncio
@pytest.mark.parametrize("layer", ["l1", "l2"])
async def test_red_h_line_names_its_site(monkeypatch, caplog, layer):
    _mix(monkeypatch, "prod", None, "true")
    entry = _entry(ROWS["S1"][3])
    st = _h(monkeypatch, "S1", **{layer: entry})
    await _h_run(st, "S1")
    lines = _diff(caplog)
    assert len(lines) == 1
    assert lines[0] == _want_line("prod", "S1", "today", layer, st["slot"])


# ---------------------------------------------------------------------------
# I. The tier-3 guard
# ---------------------------------------------------------------------------

class _Writes:
    def __init__(self, monkeypatch, existing):
        self.set_calls = []
        self.db_calls = []
        monkeypatch.setattr(scs, "set_cached", lambda k, v, t: self.set_calls.append((k, v, t)) or True)
        monkeypatch.setattr(scs, "get_cached", lambda k: dict(existing) if isinstance(existing, dict) else existing)
        self.svc = scs.StructuredComparisonService()
        self.svc._save_price_to_db = lambda *a, **k: self.db_calls.append(a)

    async def run(self, row, slot):
        brand, name, variant, _title, cat = ROWS[row]
        return await self.svc._persist_tier3_estimate(slot, brand, name, variant, REGION, dict(ESTIMATE),
                                                      category=cat)


def _genuine(row):
    return _entry(ROWS[row][3], source_method="woo_store_api")


@pytest.mark.asyncio
@pytest.mark.parametrize("row", ["S1", "S8"])
async def test_red_i_guard_keeps_a_right_genuine_entry(monkeypatch, row):
    _mix(monkeypatch, "prod", "true", None)
    monkeypatch.setenv("ENABLE_GENUINE_PRICE_CLOBBER_GUARD", "true")
    w = _Writes(monkeypatch, _genuine(row))
    assert await w.run(row, _slot(row)) is False
    assert w.set_calls == [] and w.db_calls == []


@pytest.mark.asyncio
async def test_red_i_guard_stands_down_for_a_wrong_entry(monkeypatch):
    _mix(monkeypatch, "prod", "true", None)
    monkeypatch.setenv("ENABLE_GENUINE_PRICE_CLOBBER_GUARD", "true")
    w = _Writes(monkeypatch, _genuine("S5"))
    assert await w.run("S5", _slot("S5")) is True
    assert len(w.set_calls) == 1 and w.set_calls[0][1] == ESTIMATE
    assert len(w.db_calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("row", ["S1", "S5"])
async def test_pin_i_v_off_is_main(monkeypatch, row):
    _mix(monkeypatch, "prod", None, None)
    monkeypatch.setenv("ENABLE_GENUINE_PRICE_CLOBBER_GUARD", "true")
    w = _Writes(monkeypatch, _genuine(row))
    got = await w.run(row, _slot(row))
    if row == "S1":
        assert got is True and len(w.set_calls) == 1 and len(w.db_calls) == 1
    else:
        assert got is False and w.set_calls == [] and w.db_calls == []


@pytest.mark.asyncio
async def test_pin_i_guard_unset_never_asks(monkeypatch):
    _mix(monkeypatch, "prod", "true", None)
    rec = _Rec(monkeypatch)
    w = _Writes(monkeypatch, _genuine("S1"))
    assert await w.run("S1", _slot("S1")) is True
    assert len(w.set_calls) == 1
    assert rec.texts == []


@pytest.mark.asyncio
async def test_red_i_line_names_tier3(monkeypatch, caplog):
    _mix(monkeypatch, "prod", None, "true")
    monkeypatch.setenv("ENABLE_GENUINE_PRICE_CLOBBER_GUARD", "true")
    w = _Writes(monkeypatch, _genuine("S1"))
    slot = _slot("S1")
    await w.run("S1", slot)
    lines = _diff(caplog)
    assert len(lines) == 1
    assert lines[0] == _want_line("prod", "S1", "today", "tier3", slot)


# ---------------------------------------------------------------------------
# J. What the line may hold
# ---------------------------------------------------------------------------

def test_red_j_line_holds_names_only(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    _read_row("S1", site="l1", slot=_slot("S1"))
    lines = _diff(caplog)
    assert len(lines) == 1
    for word in ("30.0", "BHD", URL, RETAILER):
        assert word not in lines[0], word


def test_red_j_long_variant_is_cut(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    brand, name, _v, title, cat = ROWS["S5"]
    whole = "Dior Sauvage " + LONG_VARIANT
    _read(_entry(title), brand, name, cat, LONG_VARIANT)
    lines = _diff(caplog)
    assert len(lines) == 1
    assert (" whole=%r title=" % whole[:512]) in lines[0]
    assert repr(whole) not in lines[0]


def test_red_j_odd_variant_stays_one_line(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    brand, name, _v, title, cat = ROWS["S5"]
    _read(_entry(title), brand, name, cat, ODD_VARIANT)
    lines = _diff(caplog)
    assert len(lines) == 1
    assert chr(10) not in lines[0] and chr(13) not in lines[0]
    assert lines[0].endswith(" title=%r" % title)


# ---------------------------------------------------------------------------
# K. The existing line
# ---------------------------------------------------------------------------

def test_pin_k_rejected_line_is_mains(monkeypatch, caplog):
    _mix(monkeypatch, "prod", None, None)
    brand, name, _v, title, cat = ROWS["S1"]
    _read_row("S1")
    rej = _rej(caplog)
    assert rej == ["[PRICE] cache_read_rejected (%s): query=%r title=%r cat=%s"
                   % ("not_exact:gender", TEXTS["S1"][0], title, cat)]


def test_red_k_rejected_line_names_the_whole_text(monkeypatch, caplog):
    _mix(monkeypatch, "prod", "true", None)
    _read_row("S5")
    rej = _rej(caplog)
    assert len(rej) == 1
    assert ("query=%r " % TEXTS["S5"][1]) in rej[0]


# ---------------------------------------------------------------------------
# L. The early returns
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("code", FOUR_IDS)
def test_pin_l_exact_gate_off(monkeypatch, caplog, code):
    _mix4(monkeypatch, "prod", code)
    monkeypatch.setenv("ENABLE_EXACT_PRICE_GATE", "false")
    rec = _Rec(monkeypatch)
    for row in ("S1", "S5"):
        assert _read_row(row) is True, row
    assert rec.texts == []
    assert _diff(caplog) == [] and _rej(caplog) == []


@pytest.mark.parametrize("code", FOUR_IDS)
def test_pin_l_titleless_entry(monkeypatch, caplog, code):
    _mix4(monkeypatch, "prod", code)
    rec = _Rec(monkeypatch)
    brand, name, variant, _title, cat = ROWS["S1"]
    entry = _entry(None)
    entry.pop("title")
    assert _read(entry, brand, name, cat, variant) is True
    assert rec.texts == []
    assert _diff(caplog) == []


def test_pin_l_not_a_dict(monkeypatch):
    _mix(monkeypatch, "prod", "true", "true")
    brand, name, variant, _title, cat = ROWS["S1"]
    assert _read("not a dict", brand, name, cat, variant) is True


# ---------------------------------------------------------------------------
# FIX1 (the adversary's rows). B1: the rejected line is cut under V; B2: uncut with V off; B3: the diff
# line's level; B4: the title and today fields cut; B5: no site, a key that is not a string.
# ---------------------------------------------------------------------------

LONG_NAME = "Sauvage EDP 100ml " + "z" * 1982
LONG_TITLE = "Dior Sauvage EDT 100ml " + "x" * 600
LONG_TODAY_NAME = "Sauvage " + "x" * 600


def test_red_k_b1_rejected_line_cut_under_v(monkeypatch, caplog):
    _mix(monkeypatch, "prod", "true", None)
    brand, name, _v, title, cat = ROWS["S5"]
    whole = "Dior Sauvage " + LONG_VARIANT
    assert _read(_entry(title), brand, name, cat, LONG_VARIANT) == False  # noqa: E712
    rej = _rej(caplog)
    assert len(rej) == 1
    assert (" query=%r title=" % whole[:512]) in rej[0]
    assert repr(whole) not in rej[0]


def test_pin_k_b2_rejected_line_uncut_with_v_off(monkeypatch, caplog):
    _mix(monkeypatch, "prod", None, None)
    title = ROWS["S5"][3]
    assert len(LONG_NAME) == 2000
    assert _read(_entry(title), "Dior", LONG_NAME, "fragrances", "EDP 100ml") == False  # noqa: E712
    assert _rej(caplog) == ["[PRICE] cache_read_rejected (%s): query=%r title=%r cat=%s"
                            % ("not_exact", "Dior " + LONG_NAME, title, "fragrances")]


def test_red_d_b3_diff_line_is_info(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    _read_row("S1", site="l1", slot=_slot("S1"))
    recs = [r for r in caplog.records if r.name == scs.logger.name and r.getMessage().startswith(DIFF)]
    assert len(recs) == 1
    assert recs[0].levelno == logging.INFO


def test_red_j_b4_long_title_is_cut(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    brand, name, variant, _title, cat = ROWS["S5"]
    assert _read(_entry(LONG_TITLE), brand, name, cat, variant) == True  # noqa: E712
    lines = _diff(caplog)
    assert len(lines) == 1
    assert lines[0].endswith(" title=%r" % LONG_TITLE[:512])
    assert repr(LONG_TITLE) not in lines[0]


def test_red_j_b4_long_name_cut_in_today(monkeypatch, caplog):
    """The real backstop reads only the first 512 characters, and the whole text begins with today's,
    so no long name gives two differing verdicts: a stand-in backstop refuses the whole text."""
    _mix4(monkeypatch, "prod", "01")
    today = "Dior " + LONG_TODAY_NAME

    def _stand_in(query_name, candidate_title, category, *a, **k):
        return (True, None) if query_name == today else (False, "not_exact")

    monkeypatch.setattr(ps, "backstop_identity_verdict", _stand_in)
    assert _read(_entry(ROWS["S5"][3]), "Dior", LONG_TODAY_NAME, "fragrances", "EDP 100ml") == True  # noqa: E712
    lines = _diff(caplog)
    assert len(lines) == 1
    assert (" today=%r whole=" % today[:512]) in lines[0]
    assert repr(today) not in lines[0]


def test_red_d_b5_no_site_prints_a_dash(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    _read_row("S1", site=None, slot=_slot("S1"))
    lines = _diff(caplog)
    assert len(lines) == 1
    assert " site=- keyhash=%s " % _kh(_slot("S1")) in lines[0]


def test_red_d_b5_key_not_a_string_prints_a_dash(monkeypatch, caplog):
    _mix4(monkeypatch, "prod", "01")
    _read_row("S1", site="l1", slot=12345)
    lines = _diff(caplog)
    assert len(lines) == 1
    assert " site=l1 keyhash=- " in lines[0]
