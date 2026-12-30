"""CK2b-K3: the rows of the store key "k3" (app/services/kb_store_key.py).

Houses and perfumes are invented. The only real names are the brand spellings of the
module's own table and of the two lists it is held against. Every row imports the module
inside the test: a missing module is an AssertionError that names it. No network, no
client, no setting. Pure ASCII, LF.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.util
import json
import random
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE = "app.services.kb_store_key"
MODULE_REL = "app/services/kb_store_key.py"
MIG_REL = "migrations/058_ck2b_store_key.sql"
READER_REL = "data/feed_walker_brand_spellings.json"
TH = "Testhouse"
PTH = "Parfum Testhouse"

#: brand, title, the key after "fragrances|". From the first stored key on the key is
#: frozen: a changed reading is a new KEY_VERSION and a new run of the backfill, never a
#: new expectation here.
GOLDEN = (
    # the plain case, the house and the size in every place
    (TH, "Ember Nine", "testhouse|embernine|-|-|bottle"),
    (TH, "Ember Nine EDP", "testhouse|embernine|EDP|-|bottle"),
    (TH, "Testhouse Ember Nine EDP 100ml", "testhouse|embernine|EDP|-|bottle"),
    (
        "TEST HOUSE",
        "Ember 50 ml Nine EDP Test-House",
        "testhouse|embernine|EDP|-|bottle",
    ),
    ("T.H. Works", "TH Works Ember EDP", "thworks|ember|EDP|-|bottle"),
    (TH, "Nuit d'Testhouse Ember EDP", "testhouse|nuitember|EDP|-|bottle"),
    (TH, "Test - House Ember EDP", "testhouse|ember|EDP|-|bottle"),
    ("Testhouse, Works", "Testhouse (Works) Ember", "testhouseworks|ember|-|-|bottle"),
    ("Otherhouse", "Testhouse Ember EDP", "otherhouse|testhouseember|EDP|-|bottle"),
    # strength
    (TH, "Ember Nine Eau de Parfum 100ml", "testhouse|embernine|EDP|-|bottle"),
    (TH, "Ember Nine L'Eau de Parfum", "testhouse|embernine|EDP|-|bottle"),
    (TH, "Ember Nine Eau de Toilette", "testhouse|embernine|EDT|-|bottle"),
    (TH, "Ember Nine Eau de Cologne", "testhouse|embernine|EDC|-|bottle"),
    (TH, "Ember Nine Extrait de Parfum", "testhouse|embernine|Extrait|-|bottle"),
    (TH, "Ember Nine Parfum 50ml", "testhouse|embernine|Parfum|-|bottle"),
    (TH, "Ember Nine Perfume 50ml", "testhouse|embernine|-|-|bottle"),
    (TH, "Ember Nine EDP & EDT", "testhouse|embernine|EDP+EDT|-|bottle"),
    (TH, "Ember Nine Parfum EDP", "testhouse|embernine|EDP+Parfum|-|bottle"),
    (TH, "Ember Parfum Extrait EDT", "testhouse|ember|EDT+Extrait+Parfum|-|bottle"),
    (TH, "Ember Pure Parfum / Extrait", "testhouse|emberpure|Extrait|-|bottle"),
    (TH, "Ember Le Parfum 50ml", "testhouse|emberleparfum|-|-|bottle"),
    (TH, "Ember Le Parfum EDP 50ml", "testhouse|emberleparfum|EDP|-|bottle"),
    (TH, "Ember L'Eau EDT", "testhouse|emberleau|EDT|-|bottle"),
    # a gender letter in brackets parts the name from its strength
    (TH, "Ember L'Eau (M) Parfum 100ml", "testhouse|emberleau|Parfum|men|bottle"),
    (TH, "Ember L'Eau (M)(W) Parfum", "testhouse|emberleau|Parfum|unisex|bottle"),
    (TH, "Homme L'Eau (M) Parfum", "testhouse|hommeleau|Parfum|men|bottle"),
    (TH, "Men L'Eau (M) Parfum", "testhouse|leau|Parfum|men|bottle"),
    (TH, "Ember L (W) Eau de Parfum", "testhouse|emberl|EDP|women|bottle"),
    (TH, "L (W) Eau de Parfum 50ml", "testhouse|l|EDP|women|bottle"),
    (TH, "Ember L'Eau (M) Testhouse Parfum", "testhouse|emberleau|Parfum|men|bottle"),
    (TH, "Ember L'Eau Testhouse (M) Parfum", "testhouse|emberleau|Parfum|men|bottle"),
    (TH, "Ember L Testhouse (W) Eau Parfum", "testhouse|emberl|EDP|women|bottle"),
    (
        TH,
        "Ember L'Eau (M) Parfum - Luxury Woody Perfume",
        "testhouse|emberleau|Parfum|men|bottle",
    ),
    # an L'Eau as a Parfum, or the Eau de Parfum: both strengths are written
    (TH, "Ember L'Eau Parfum (M)", "testhouse|emberleau|EDP+Parfum|men|bottle"),
    (TH, "Ember L Eau Parfum 100ml", "testhouse|emberleau|EDP+Parfum|-|bottle"),
    (TH, "Ember Bleau Parfum", "testhouse|emberbleau|Parfum|-|bottle"),
    (TH, "Ember L'Eau Testhouse Parfum", "testhouse|emberleau|EDP+Parfum|-|bottle"),
    (TH, "L'Eau Parfum Ember Nine", "testhouse|leauembernine|EDP+Parfum|-|bottle"),
    # ... but the word may be one of the house
    (PTH, "Ember L'Eau Parfum Testhouse 50ml", "parfumtesthouse|emberleau|-|-|bottle"),
    (
        PTH,
        "Ember L'Eau (M) de Parfum Testhouse",
        "parfumtesthouse|emberleau|-|men|bottle",
    ),
    # a gender in brackets or a size inside a strength goes behind it
    (TH, "Ember Eau (M) de Parfum 100ml", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember Eau de (W) Parfum", "testhouse|ember|EDP|women|bottle"),
    (TH, "Ember Eau (M)(W) de Parfum", "testhouse|ember|EDP|unisex|bottle"),
    (TH, "Ember L'Eau (M) de Parfum", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember Eau 100ml de Parfum", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember Eau (M) de (W) Parfum", "testhouse|ember|EDP|unisex|bottle"),
    (TH, "Ember Eau - De - Parfum 50ml", "testhouse|ember|EDP|-|bottle"),
    (TH, "Pour Homme Eau (M) de Toilette", "testhouse|homme|EDT|men|bottle"),
    (TH, "Ember Eua de Perfume (M)", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember Eau di Toilette", "testhouse|ember|EDT|-|bottle"),
    (TH, "Ember Eua de Toiette", "testhouse|ember|EDT|-|bottle"),
    (TH, "Ember L'Eau (M) de Cologne", "testhouse|emberleaucologne|-|men|bottle"),
    # ... and the "L'Eau" of an "L'Eau de Toilette" is part of the strength, as in one piece
    (TH, "Ember L'Eau (M) de Toilette", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember L'Eau (M) de Toiette", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember Eau 24ml de Parfum Pack", "testhouse|ember|EDP|-|multi"),
    (TH, "Ember Eau 50ml | de Parfum | Luxury Perfume", "testhouse|ember|EDP|-|bottle"),
    # ... behind its last word, however that goes on
    (
        TH,
        "Ember Eau (M) de Cologne\u0439",
        "testhouse|embereaucologne\u0439|-|men|bottle",
    ),
    # ... a number glued to that word is read as it stands, but only with nothing inside
    (TH, "Ember Eau de Parfum3.4 oz", "testhouse|embereauparfum3.|-|-|bottle"),
    (TH, "Ember Eau de Cologne24", "testhouse|embereaucologne24|-|-|bottle"),
    (TH, "Ember Eau du Parfum24", "testhouse|embereauparfum24|-|-|bottle"),
    # a bracket that does not close inside the strength does not count
    (TH, "Ember Eau (de Parfum)", "testhouse|ember|EDP|-|bottle"),
    (
        TH,
        "Ember Eau (de Parfum + Body Lotion)",
        "testhouse|emberbodylotion|EDP|-|set",
    ),
    (TH, "Ember Eau (de Parfum + Nine)", "testhouse|embernine|EDP|-|set"),
    (TH, "Ember Eau (M) (de Parfum + Nine)", "testhouse|embernine|EDP|men|set"),
    (TH, "Ember Eau Unisex (de Parfum + Nine)", "testhouse|embernine|EDP|unisex|set"),
    (TH, "(Ember Eau) (de Parfum + Nine)", "testhouse|embernine|EDP|-|set"),
    (TH, "Ember Eau ((de Parfum + Nine))", "testhouse|embernine|EDP|-|set"),
    (TH, "Ember Eau (((de Parfum + Nine)))", "testhouse|embernine|EDP|-|set"),
    (TH, "Ember Eau 50ml (de Parfum + Nine)", "testhouse|embernines50|EDP|-|set"),
    (TH, "Ember Eau 3.4 oz (de Parfum + Nine)", "testhouse|embernineoz3.4|EDP|-|set"),
    (TH, "Ember Eau (de Parfum + Mini)", "testhouse|embermini|EDP|-|set"),
    (TH, "Ember 2 pcs Eau (de Parfum + Oil)", "testhouse|emberoilx2|EDP|-|set"),
    (TH, "Ember Refill Eau (de Parfum + Oil)", "testhouse|emberoil|EDP|-|set"),
    (TH, "Ember Eau (de Parfum+)", "testhouse|ember|EDP|-|set"),
    (TH, "Ember Eau 50ml (de Parfum+", "testhouse|embers50|EDP|-|set"),
    # ... but only a plus right behind the strength takes it away
    (TH, "Eau (de Parfum) Uomo Ember", "testhouse|uomoember|EDP|men|bottle"),
    (TH, "Ember Eau (de Parfum M)", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember Eau (de Parfum M) + Oil", "testhouse|emberoil|EDP|men|set"),
    # ... and a closing one stays
    (
        TH,
        "(Ember Eau) de Parfum\u0439 + Nine",
        "testhouse|embereauparfum\u0439nine|-|-|set",
    ),
    # "Eau de Testhouse" is a name: no strength is made of it and the word behind it
    (TH, "Eau de Testhouse (Femme) Perfume 90ml", "testhouse|eau|-|women|bottle"),
    (TH, "Testhouse L'Eau de Testhouse (M) Perfume", "testhouse|leau|-|men|bottle"),
    (TH, "Eau de Testhouse 90ml Perfume", "testhouse|eau|-|-|bottle"),
    (TH, "Ember - Eau de Testhouse - Perfume", "testhouse|embereau|-|-|bottle"),
    (TH, "Ember Eau de Testhouse Perfume", "testhouse|embereau|-|-|bottle"),
    (TH, "Ember L'Eau de Testhouse Perfume", "testhouse|emberleau|-|-|bottle"),
    (TH, "Exclusive Ember Eue du Testhouse Perfume", "testhouse|embereuedu|-|-|bottle"),
    (TH, "Eau de Testhouse Eau de Toilette", "testhouse|eau|EDT|-|bottle"),
    (TH, "Ember Bleau de Testhouse Parfum", "testhouse|emberbleau|Parfum|-|bottle"),
    (TH, "Ember Eua di Testhouse Perfume", "testhouse|embereuadi|-|-|bottle"),
    (TH, "Ember Eau de Testhouse Parfum", "testhouse|embereau|Parfum|-|bottle"),
    (TH, "Ember Eau de - Testhouse Parfum", "testhouse|embereau|Parfum|-|bottle"),
    (
        TH,
        "Ember Eau Nine de Testhouse Parfum",
        "testhouse|embereaunine|Parfum|-|bottle",
    ),
    (TH, "Ember Eau Her de Testhouse Parfum", "testhouse|embereau|Parfum|women|bottle"),
    (TH, "Ember Eau (M) de Testhouse Parfum", "testhouse|embereau|Parfum|men|bottle"),
    (TH, "Ember Eau de (M) Testhouse Parfum", "testhouse|embereau|Parfum|men|bottle"),
    (TH, "Ember Eau (M) Testhouse Parfum", "testhouse|embereau|Parfum|men|bottle"),
    (TH, "Ember Eau Testhouse (M) de Parfum", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember Eau (M) Testhouse de Parfum", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember Eau 24ml Testhouse Pack EDP", "testhouse|embereau|EDP|-|multi"),
    (TH, "Ember Eau de Nuit 24ml Testhouse Pack", "testhouse|embereaunuit|-|-|multi"),
    # ... and "Eau d'Onyx" is read as "Eau de Onyx"
    ("Onyx", "Nine Eau de Onyx Parfum", "onyx|nineeau|Parfum|-|bottle"),
    ("Onyx", "Nine Eau d'Onyx Parfum", "onyx|nineeau|Parfum|-|bottle"),
    ("Test House", "Nine Eau d'Test House Parfum", "testhouse|nineeau|Parfum|-|bottle"),
    (
        "Test House",
        "Nine Eau d'Test - House Parfum",
        "testhouse|nineeau|Parfum|-|bottle",
    ),
    ("Onyx", "Nine Eau d' Onyx Parfum", "onyx|nineeau|Parfum|-|bottle"),
    ("Dior", "Nine Eau d'Christian Dior Parfum", "dior|nineeau|Parfum|-|bottle"),
    ("Arabiyat", "Nine Eau d'Prestige Parfum", "arabiyat|nineeau|Parfum|-|bottle"),
    ("Onyx", "Nuit d'Onyx EDP", "onyx|nuit|EDP|-|bottle"),
    ("Onyx", "d'Onyx Nine EDP", "onyx|nine|EDP|-|bottle"),
    ("Onyx", "Nine Eau d'Ash Parfum", "onyx|nineeaudash|Parfum|-|bottle"),
    ("Dtesthouse", "Nine Eau Dtesthouse Parfum", "dtesthouse|nine|EDP|-|bottle"),
    (TH, "Eau de Testhouse + Body Lotion", "testhouse|eaubodylotion|-|-|set"),
    (TH, "Le Beau de Testhouse + Ember", "testhouse|lebeauember|-|-|set"),
    # a gender without brackets may be a word of the name: it stays, with both strengths
    (TH, "Ember Eau Pour Homme de Parfum", "testhouse|embereau|EDP+Parfum|men|bottle"),
    (TH, "Ember L'Eau Her de Parfum", "testhouse|emberleau|EDP+Parfum|women|bottle"),
    (TH, "Ember Eau M de Parfum", "testhouse|embereaum|EDP+Parfum|-|bottle"),
    (TH, "Ember Eau de Her de Parfum", "testhouse|embereau|EDP+Parfum|women|bottle"),
    (TH, "Ember Eau de M Perfume", "testhouse|embereaum|-|-|bottle"),
    (TH, "Ember Eau Pour Homme de Perfume", "testhouse|embereau|-|men|bottle"),
    # ... inside "Eau de Toilette" the halves stay as well: no strength is read
    (
        TH,
        "Ember Eau Pour Homme de Toilette",
        "testhouse|embereautoilette|-|men|bottle",
    ),
    (TH, "Ember Eau de Femme Parfum", "testhouse|embereau|Parfum|women|bottle"),
    (TH, "Ember Eau Nine de Parfum", "testhouse|embereaunine|Parfum|-|bottle"),
    (TH, "Ember Bleau (M) de Parfum", "testhouse|emberbleau|Parfum|men|bottle"),
    # ... and a word that only ends with an "eau" or an "eue" is none
    (TH, "Ember Beau Pour Homme de Parfum", "testhouse|emberbeau|Parfum|men|bottle"),
    (TH, "Ember Bleue de Parfum", "testhouse|emberbleue|Parfum|-|bottle"),
    (
        TH,
        "Ember EDP L (M) Eau de Nuit - Luxury Perfume",
        "testhouse|emberleaunuit|EDP|men|bottle",
    ),
    (
        TH,
        "Ember EDP L (M) Eau Parfums - Luxury Perfume",
        "testhouse|emberleau|EDP|men|bottle",
    ),
    (
        TH,
        "Ember EDP L'Eau (M) Luxury Perfume",
        "testhouse|emberleauluxury|EDP|men|bottle",
    ),
    (TH, "Ember Eau de Parfum Intense", "testhouse|emberintense|EDP|-|bottle"),
    (TH, "Ember, Eue De Parfum 75ml", "testhouse|ember|EDP|-|bottle"),
    (TH, "Emberoudeau De Parfum 100Ml", "testhouse|emberoud|EDP|-|bottle"),
    (TH, "Emberoudeau De Toillete 100Ml", "testhouse|emberoud|EDT|-|bottle"),
    (TH, "Ember Oudedp 85 Ml", "testhouse|emberoud|EDP|-|bottle"),
    (TH, "Ember Oudedt 85 Ml", "testhouse|emberoud|EDT|-|bottle"),
    (TH, "Ember 2Eau De Parfum 50ml", "testhouse|ember2|EDP|-|bottle"),
    (TH, "EDTAsh Of Ember 90ml", "testhouse|ashofember|EDT|-|bottle"),
    (TH, "EDPAsh Of Ember 90ml", "testhouse|ashofember|EDP|-|bottle"),
    (TH, "Ember Eau De Parfumfor Women", "testhouse|ember|EDP|women|bottle"),
    (TH, "Ember ParfumNatural Spray 90ml", "testhouse|ember|Parfum|-|bottle"),
    (TH, "Emberoudeau De ParfumNatural Spray", "testhouse|emberoud|EDP|-|bottle"),
    (TH, "Ember Limited Edtion EDP", "testhouse|emberlimitededtion|EDP|-|bottle"),
    (TH, "E.D.P. 100ML Ember PARFUM", "testhouse|ember|EDP+Parfum|-|bottle"),
    (TH, "Blue D P Ember 50ml", "testhouse|bluedpember|-|-|bottle"),
    (TH, "Ember E D Poudre EDT", "testhouse|emberedpoudre|EDT|-|bottle"),
    (TH, "Ember Eau Parfumee 100ml", "testhouse|embereauparfumee|-|-|bottle"),
    (TH, "Ember Nouveau Parfum 50ml", "testhouse|embernouveau|Parfum|-|bottle"),
    (TH, "Ember Parfumforest 50ml", "testhouse|emberparfumforest|-|-|bottle"),
    # gender
    (TH, "Ember for Men EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember P/Homme EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember P/Hommes EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember P/Femme EDT", "testhouse|ember|EDT|women|bottle"),
    (TH, "Ember (W) EDT", "testhouse|ember|EDT|women|bottle"),
    (TH, "Ember [F] EDT", "testhouse|ember|EDT|women|bottle"),
    (TH, "Ember {M} EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember Men's EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember (U) EDT", "testhouse|ember|EDT|unisex|bottle"),
    (TH, "Ember for Women & Men EDT", "testhouse|ember|EDT|unisex|bottle"),
    (TH, "Ember for Her (M) EDT", "testhouse|ember|EDT|unisex|bottle"),
    (TH, "Pour Homme EDT 100ml", "testhouse|homme|EDT|men|bottle"),
    (TH, "Testhouse Man EDT", "testhouse|man|EDT|men|bottle"),
    (TH, "Testhouse Man Ember EDT", "testhouse|manember|EDT|men|bottle"),
    (TH, "Man Seedtime EDT", "testhouse|manseedtime|EDT|men|bottle"),
    (TH, "Man Ember Nine EDT", "testhouse|embernine|EDT|men|bottle"),
    (TH, "Men Ember EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "L'Homme Ember EDT", "testhouse|lhommeember|EDT|men|bottle"),
    (TH, "L HOMME EMBER EDT", "testhouse|lhommeember|EDT|men|bottle"),
    (TH, "L HOMMES EMBER EDT", "testhouse|lhommesember|EDT|-|bottle"),
    (TH, "Lady Ember EDP", "testhouse|ladyember|EDP|women|bottle"),
    (TH, "Ember Male Female EDP", "testhouse|embermalefemale|EDP|unisex|bottle"),
    (TH, "Pour Homme Ember EDT", "testhouse|hommeember|EDT|men|bottle"),
    (TH, "For Her Ember EDP", "testhouse|herember|EDP|women|bottle"),
    (TH, "Pour Homme Ember Nine EDT", "testhouse|embernine|EDT|men|bottle"),
    (TH, "Testhouse - Pour Homme Ember EDT", "testhouse|hommeember|EDT|men|bottle"),
    (TH, "(Testhouse) Man Ember EDT", "testhouse|manember|EDT|men|bottle"),
    (TH, "Testhouse - For Her Ember EDP", "testhouse|herember|EDP|women|bottle"),
    (TH, "(Testhouse) For Her Ember EDP", "testhouse|herember|EDP|women|bottle"),
    (TH, "Pour EDT Homme Ember", "testhouse|hommeember|EDT|men|bottle"),
    (TH, "Uomo for Men EDT", "testhouse|uomo|EDT|men|bottle"),
    # what stands behind the first strength or size does not change what opens the title
    (TH, "Pour Homme EDT - Ash Noir", "testhouse|hommeashnoir|EDT|men|bottle"),
    (TH, "EDP for Women - Ash Noir", "testhouse|ashnoir|EDP|women|bottle"),
    (TH, "For Her EDP 50ml Ash Noir", "testhouse|herashnoir|EDP|women|bottle"),
    (TH, "Women 50ml - Ash Noir", "testhouse|womenashnoir|-|women|bottle"),
    (TH, "Uomo 3.4 oz Ash Noir", "testhouse|uomoashnoir|-|men|bottle"),
    (TH, "Uomo Parfum - Ash Noir", "testhouse|uomoashnoir|Parfum|men|bottle"),
    (TH, "Uomo Extrait Ash Noir", "testhouse|uomoashnoir|Extrait|men|bottle"),
    (TH, "Uomo for Men (M) EDC Ash Noir", "testhouse|uomoashnoir|EDC|men|bottle"),
    (TH, "Her Set EDP 9ml + Shower Gel", "testhouse|hershowergels9|EDP|women|set"),
    (TH, "Man Ember EDT 9ml Ash Noir", "testhouse|manemberashnoir|EDT|men|bottle"),
    (TH, "Tester - Pour Homme EDT", "testhouse|homme|EDT|men|tester"),
    (TH, "(Tester) Uomo EDT - Ash Noir", "testhouse|uomoashnoir|EDT|men|tester"),
    (TH, "Gift Set Man EDT 9ml + Shower Gel", "testhouse|manshowergels9|EDT|men|set"),
    (TH, "Tester Man Ember EDT", "testhouse|manember|EDT|men|tester"),
    (TH, "Tester Ember Man EDT", "testhouse|ember|EDT|men|tester"),
    (TH, "EDT Tester Man Ember", "testhouse|manember|EDT|men|tester"),
    (TH, "2 Pack Man Ember EDT", "testhouse|manemberx2|EDT|men|multi"),
    (TH, "Gift for Her - Ember EDP 50ml", "testhouse|ember|EDP|women|bottle"),
    # goods, formats and editions behind the gender word are no name of their own
    (TH, "Pour Homme 75 gm", "testhouse|homme75g|-|men|bottle"),
    (TH, "Uomo Limited Edition EDT", "testhouse|uomolimitededition|EDT|men|bottle"),
    (TH, "Men Shower Gel 200ml", "testhouse|showergel|-|men|bottle"),
    (TH, "Man Ember Deo Stick 75 g", "testhouse|manemberdeostick75g|-|men|bottle"),
    (TH, "Pour Homme After Dark EDT", "testhouse|afterdark|EDT|men|bottle"),
    (TH, "Man Ember Hair Mist 9ml", "testhouse|manemberhairmist|-|men|bottle"),
    (TH, "Man Ember Nine Hair Mist", "testhouse|emberninehairmist|-|men|bottle"),
    # ... and in front of it they are passed over, but not with "for"
    (TH, "Shower Gel Pour Homme 200ml", "testhouse|hommeshowergel|-|men|bottle"),
    (
        TH,
        "(Tester) Limited Edition - Pour Homme EDT",
        "testhouse|hommelimitededition|EDT|men|tester",
    ),
    (TH, "Shower Gel (Testhouse) Uomo 9ml", "testhouse|uomoshowergel|-|men|bottle"),
    # ... in brackets too, but not another word there
    (TH, "(Shower Gel) Uomo 200ml", "testhouse|uomoshowergel|-|men|bottle"),
    (
        TH,
        "(Tester - Limited Edition) Uomo EDT",
        "testhouse|uomolimitededition|EDT|men|tester",
    ),
    (TH, "(Ember) Uomo EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "(For Him) Ember EDT", "testhouse|ember|EDT|men|bottle"),
    (TH, "Body Mist for Her 9ml", "testhouse|bodymist|-|women|bottle"),
    (TH, "Body Mist - for Her 9ml", "testhouse|bodymist|-|women|bottle"),
    # the strength in front: "for" says whom it is for, "pour" may be the name
    (TH, "Tester EDP 9ml for Her - Ember", "testhouse|ember|EDP|women|tester"),
    (TH, "EDP for Her 9ml + Body Lotion", "testhouse|bodylotions9|EDP|women|set"),
    (TH, "EDT Pour Homme 9ml + Shower Gel", "testhouse|hommeshowergels9|EDT|men|set"),
    (TH, "Men Ember EDT 9ml Ash Noir", "testhouse|emberashnoir|EDT|men|bottle"),
    (TH, "Man Ember Nine EDT Noir", "testhouse|emberninenoir|EDT|men|bottle"),
    (TH, "Man Ash Noir", "testhouse|ashnoir|-|men|bottle"),
    (TH, "Men's - Ash Noir EDT", "testhouse|ashnoir|EDT|men|bottle"),
    (TH, "EDT for Men 9ml - Ash Noir", "testhouse|ashnoir|EDT|men|bottle"),
    (TH, "Perfume for Men 9ml - Ash Noir", "testhouse|ashnoir|-|men|bottle"),
    (TH, "EDT Man Ember 9ml", "testhouse|manember|EDT|men|bottle"),
    # kind of pack
    (TH, "Ember EDP 100ml Tester", "testhouse|ember|EDP|-|tester"),
    (TH, "Ember EDP (Tester without Cap)", "testhouse|ember|EDP|-|tester"),
    (TH, "Ember Gift Set EDP Tester", "testhouse|ember|EDP|-|tester"),
    (TH, "Ember Refill EDP 100ml", "testhouse|ember|EDP|-|refill"),
    (TH, "Ember EDP 100ml (Refillable)", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP Sample 2ml", "testhouse|ember|EDP|-|sample"),
    (TH, "Ember EDP Refill Sample 2ml", "testhouse|ember|EDP|-|sample"),
    (TH, "Ember Miniature EDP 5ml", "testhouse|emberminiature|EDP|-|sample"),
    (TH, "Ember Pack of 2 EDP 100ml", "testhouse|emberx2|EDP|-|multi"),
    (TH, "Ember 24 Pack of 2 EDP", "testhouse|ember24x2|EDP|-|multi"),
    (TH, "Ember 212 Pack EDP", "testhouse|ember212|EDP|-|bottle"),
    (TH, "Ember Set of 2 EDP 50ml", "testhouse|embers50x2|EDP|-|set"),
    (TH, "Ember EDP 100ml 3 pcs", "testhouse|emberx3|EDP|-|multi"),
    (TH, "Ember EDP 100ml 1 pc", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP 24 ml Pack", "testhouse|ember|EDP|-|multi"),
    (TH, "Ember 24ml Pack", "testhouse|ember|-|-|multi"),
    (TH, "Ember EDP 24 ml Pack of 2", "testhouse|emberx2|EDP|-|multi"),
    (TH, "Ember Gift Set", "testhouse|ember|-|-|set"),
    (TH, "Ember G/S EDP 50ml", "testhouse|embers50|EDP|-|set"),
    (TH, "Ember Set EDP 7,5ml + 100ml", "testhouse|embers100+7.5|EDP|-|set"),
    (TH, "Ember EDP 100ml + Lotion 75ml", "testhouse|emberlotions100+75|EDP|-|set"),
    (TH, "Ember EDP 100ml + Mini 10ml", "testhouse|emberminis100+10|EDP|-|set"),
    (TH, "Ember EDP 50ml + Lotion 50ml", "testhouse|emberlotions50+50|EDP|-|set"),
    (TH, "Ember EDP Set 50ml 2 Pieces", "testhouse|embers50x2|EDP|-|set"),
    (TH, "Ember EDP 50ml + Testhouse Nine 50ml", "testhouse|embernines50+50|EDP|-|set"),
    (TH, "Ember Miniature Gift Set 5ml", "testhouse|emberminiatures5|-|-|set"),
    (TH, "Ember Set 0.3oz + 3.4 fl oz", "testhouse|emberoz3.4+0.3|-|-|set"),
    (TH, "Ember Set 100ml + 1.7 oz", "testhouse|embers100oz1.7|-|-|set"),
    (TH, "Ember EDP Gift for Her", "testhouse|ember|EDP|women|bottle"),
    (TH, "Ember EDP Gift Forest", "testhouse|emberforest|EDP|-|set"),
    (TH, "Ember Perfume + Oil", "testhouse|emberoil|-|-|set"),
    (TH, "Ember EDP + 2 Oils", "testhouse|ember2oils|EDP|-|set"),
    (TH, "Ember (EDP 100ml) + Oil", "testhouse|emberoils100|EDP|-|set"),
    (TH, "Ember EDP 100ml (M) + Oil", "testhouse|emberoils100|EDP|men|set"),
    (TH, "Ember Mist SPF 50+ Vanilla", "testhouse|embermistspf50vanilla|-|-|bottle"),
    (TH, "Ember EDP+", "testhouse|ember|EDP|-|bottle"),
    # the words of the name
    (TH, "Ember Hair Mist 50ml", "testhouse|emberhairmist|-|-|bottle"),
    (TH, "Ember Bukhoor 100 gms", "testhouse|emberbukhoor100g|-|-|bottle"),
    (TH, "The One Ember and Ash EDP", "testhouse|1emberash|EDP|-|bottle"),
    (TH, "Ember With You EDP", "testhouse|emberwithyou|EDP|-|bottle"),
    (TH, "Ember No. 5 EDP", "testhouse|emberno5|EDP|-|bottle"),
    (TH, "Ember X EDP", "testhouse|emberx|EDP|-|bottle"),
    (TH, "Ember M EDP", "testhouse|emberm|EDP|-|bottle"),
    (TH, "Ember's Nine EDP", "testhouse|embersnine|EDP|-|bottle"),
    (TH, "Ember&#8217;s Nine EDP", "testhouse|embersnine|EDP|-|bottle"),
    (TH, "Emb\u00e9r N\u00efne EDP", "testhouse|embernine|EDP|-|bottle"),
    (TH, "Ember \u00c6on EDP", "testhouse|ember\u00e6on|EDP|-|bottle"),
    # shop shorthand and shop words
    (TH, "Ember EDP 100ml Natural Spray", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP Spray Natural 100ml", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP 1,000 ml", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP/S 100ML", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP TS 10ML", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP V100ML", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDT NS 50 ML", "testhouse|ember|EDT|-|bottle"),
    (TH, "Ember EDT 50 ML SP", "testhouse|ember|EDT|-|bottle"),
    (TH, "Ember Women100ml EDT", "testhouse|ember|EDT|women|bottle"),
    (TH, "Ember EDP 3.4 oz / 100ml", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember (New Packaging) EDP", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember New EDP", "testhouse|embernew|EDP|-|bottle"),
    (TH, "Exclusive Testhouse Ember EDP", "testhouse|ember|EDP|-|bottle"),
    (TH, "Exclusive Ember EDP", "testhouse|exclusiveember|EDP|-|bottle"),
    (TH, "Testhouse Exclusive Ember", "testhouse|exclusiveember|-|-|bottle"),
    # a shop's sales text leaves the name ...
    (TH, "Ember EDP | Luxury Perfume", "testhouse|ember|EDP|-|bottle"),
    (
        TH,
        "Ember EDP - Woody Spicy Scent for Men & Women",
        "testhouse|ember|EDP|unisex|bottle",
    ),
    (TH, "Ember EDT \u2013 Long-Lasting Men's Scent", "testhouse|ember|EDT|men|bottle"),
    (TH, "Ember, EDP 100ml, Elegant Fragrance", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember Set EDP 9ml + 5ml | Luxury Scent", "testhouse|embers9+5|EDP|-|set"),
    (TH, "Man Ember EDT - Luxury Perfume", "testhouse|manember|EDT|men|bottle"),
    (TH, "Oud Ember EDP - Luxury Perfume", "testhouse|oudember|EDP|-|bottle"),
    (TH, "Ember Hair Mist EDP - Luxury Scent", "testhouse|emberhairmist|EDP|-|bottle"),
    # ... only there, only whole, and only where the perfume and its strength are named
    (TH, "Ember EDP Luxury Perfume", "testhouse|emberluxury|EDP|-|bottle"),
    (TH, "Luxury Perfume - Ember EDP", "testhouse|luxuryember|EDP|-|bottle"),
    (TH, "Ember EDP | Luxury Woody", "testhouse|emberluxurywoody|EDP|-|bottle"),
    (TH, "Ember EDP | Luxury Perfume 9ml", "testhouse|emberluxury|EDP|-|bottle"),
    (TH, "Ember EDP | Luxury Perfume 9", "testhouse|emberluxury9|EDP|-|bottle"),
    (TH, "Ember EDP | Niche Perfume (Oil)", "testhouse|embernicheoil|EDP|-|bottle"),
    (
        TH,
        "Ember EDP | Scent + Elegant Scent",
        "testhouse|emberscentelegantscent|EDP|-|set",
    ),
    (TH, "Ember 100ml | Luxury Perfume", "testhouse|emberluxury|-|-|bottle"),
    (TH, "Ember 100ml | Luxury EDP Perfume", "testhouse|emberluxury|EDP|-|bottle"),
    (TH, "Ember EDP - Noir - Luxury Perfume", "testhouse|embernoirluxury|EDP|-|bottle"),
    (TH, "Ember EDP, Fresh, Luxury Perfume", "testhouse|emberfreshluxury|EDP|-|bottle"),
    (TH, "Pour Homme EDT - Luxury Perfume", "testhouse|hommeluxury|EDT|men|bottle"),
    (TH, "Oud EDP - Luxury Perfume", "testhouse|oudluxury|EDP|-|bottle"),
    (TH, "White Musk EDP - Luxury Perfume", "testhouse|whitemuskluxury|EDP|-|bottle"),
    (TH, "Hair Mist EDP - Luxury Perfume", "testhouse|hairmistluxury|EDP|-|bottle"),
    (
        TH,
        "Long Lasting EDP - Luxury Scent",
        "testhouse|longlastingluxuryscent|EDP|-|bottle",
    ),
    (TH, "Citrus EDP - Luxury Perfume", "testhouse|citrusluxury|EDP|-|bottle"),
    (TH, "Mini EDP - Luxury Perfume", "testhouse|miniluxury|EDP|-|sample"),
    (TH, "Ember EDP - Perfume for Men", "testhouse|ember|EDP|men|bottle"),
    (TH, "Ember EDP - Scent for Men", "testhouse|ember|EDP|men|bottle"),
    (TH, "EDP - Luxury Perfume", "testhouse|luxury|EDP|-|bottle"),
    (TH, "Set EDP + Oil - Luxury Scent", "testhouse|oilluxuryscent|EDP|-|set"),
    (
        TH,
        "Ember EDP - Long Lasting Noir",
        "testhouse|emberlonglastingnoir|EDP|-|bottle",
    ),
    (TH, "Ember EDP 100ml - Noir", "testhouse|embernoir|EDP|-|bottle"),
    (TH, "Ember \u2013 Luxury Noir EDP", "testhouse|emberluxurynoir|EDP|-|bottle"),
    # one general word is a name once the strength or the gender stands beside it
    (TH, "Oud EDP", "testhouse|oud|EDP|-|bottle"),
    (TH, "Oud for Men", "testhouse|oud|-|men|bottle"),
    (TH, "Oud Ember 100ml", "testhouse|oudember|-|-|bottle"),
    # kb_parse finds no name in this one, the key does
    (TH, "Testhouse Original EDC", "testhouse|original|EDC|-|bottle"),
    # the text tools of kb_text_clean and kb_parse: a change there moves keys as well
    (TH, "Ember\u2122 EDP", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP \uff11\uff10\uff10\uff4d\uff4c", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember \u2116 5 EDP", "testhouse|emberno5|EDP|-|bottle"),
    (TH, "Stra\u00dfe EDP", "testhouse|strasse|EDP|-|bottle"),
    (TH, "Caf&eacute; Noir EDP", "testhouse|cafenoir|EDP|-|bottle"),
    (TH, "Ember&#x27;s EDP", "testhouse|embers|EDP|-|bottle"),
    (TH, "Ember EDP\u200bTester", "testhouse|ember|EDP|-|tester"),
    (TH, "Ember Tes\u00adter EDP", "testhouse|ember|EDP|-|tester"),
    (TH, "Ember \u0439 EDP", "testhouse|ember\u0439|EDP|-|bottle"),
    (TH, "Ember \u00f8n EDP", "testhouse|ember\u00f8n|EDP|-|bottle"),
    (TH, "Ember EDP 100,00 ml", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember EDP 3,4 oz", "testhouse|ember|EDP|-|bottle"),
    (TH, "Ember 7.5 EDP", "testhouse|ember7.5|EDP|-|bottle"),
    # the copy signal of kb_parse is silent on these four
    (TH, "Testhouse Replica Ember EDP", "testhouse|replicaember|EDP|-|bottle"),
    ("TW", "Ember EDP - by Test Works", "tw|embertestworks|EDP|-|bottle"),
    ("Test Paris", "Ember EDP - by Test", "testparis|embertest|EDP|-|bottle"),
    ("Yves Saint Laurent", "Ember EDP - by YSL", "yvessaintlaurent|ember|EDP|-|bottle"),
    # the table of houses
    ("D&amp;G", "Dolce & Gabbana Ember EDP", "dolcegabbana|ember|EDP|-|bottle"),
    ("Christian Dior", "Dior Ember EDT", "dior|ember|EDT|-|bottle"),
    ("Arabiyat", "Prestige Ember EDP", "arabiyat|ember|EDP|-|bottle"),
    ("Arabiyat", "Ember Prestige EDP", "arabiyat|ember|EDP|-|bottle"),
    ("Arabiyat Prestige", "Ember EDP", "arabiyat|ember|EDP|-|bottle"),
    (TH, "Prestige Ember EDP", "testhouse|prestigeember|EDP|-|bottle"),
)

#: every word of the rules: titles, the words that stand in them, the key's tail
WORDS = (
    (
        ("Ember Nine %s", "Ember %s Nine", "%s Ember Nine"),
        "EDP/LEDP/EDPV/E.D.P/E.D.P./Eau de Parfum/Eau du Parfum/Eau di Parfum/"
        "Eue de Parfum/Eau Parfum/Eau de Parum/Eau de Perfum/Eau de Parfums/"
        "Eau de Parfume/Eau de Perfume/L'Eau de Parfum/L Eau de Parfum",
        "embernine|EDP|-|bottle",
    ),
    (
        ("Ember Nine %s", "Ember %s Nine", "%s Ember Nine"),
        "EDT/LEDT/EDTV/E.D.T./Eau de Toilette/Eau de Toilet/Eau de Toilete/"
        "Eau de Toillete/Eau de Toiette/L'Eau de Toilette/L Eau de Toilette",
        "embernine|EDT|-|bottle",
    ),
    (
        ("Ember Nine %s", "Ember %s Nine", "%s Ember Nine"),
        "EDC/E.D.C./Eau de Cologne",
        "embernine|EDC|-|bottle",
    ),
    (
        ("Ember Nine %s", "Ember %s Nine", "%s Ember Nine"),
        "Extrait/Extrait de Parfum/Extrait de Perfume/Extrait Parfum/Extrait Perfume",
        "embernine|Extrait|-|bottle",
    ),
    (
        ("Ember %s EDP", "Ember EDP %s"),
        "the/and/by/de/pour/for/spray/sp/spy/vapo/vaporisateur/parfums/perfume/"
        "perfumes/fragrance/fragrances/refillable/pack/100ml/100 ml/100mlml/7.5ml/"
        "3.4oz/3.4 fl oz/natural spray/natural vapo/packing/new packaging/with cap/"
        "without cap/w cap/w o cap",
        "ember|EDP|-|bottle",
    ),
    (("Test%s House Ember EDP",), " |/ -/,/;/\u2013/\u2014", "ember|EDP|-|bottle"),
    # no pack of nine: a bar, a dash or a comma ends what belongs together
    (
        ("Ember 9%s Pieces of Oud EDP",),
        " |/ -/ --/,/;/\u2013/\u2014",
        "ember9piecesofoud|EDP|-|bottle",
    ),
    (
        ("Ember %s EDT",),
        "men/man/mens/homme/hommes/him/gents/uomo/herren",
        "ember|EDT|men|bottle",
    ),
    (
        ("Ember %s EDT",),
        "women/woman/womens/femme/femmes/her/ladies/donna/damen",
        "ember|EDT|women|bottle",
    ),
    (
        ("Ember (%s) EDT", "Ember [%s] EDT", "Ember {%s} EDT", "(%s) Ember EDT"),
        "M/m/ M /Men/Man/For Men/For Him/Pour Homme",
        "ember|EDT|men|bottle",
    ),
    (
        ("Ember (%s) EDT", "Ember [%s] EDT", "Ember {%s} EDT", "(%s) Ember EDT"),
        "W/w/F/f/ W /Women/Woman/For Women/For Her/Pour Femme",
        "ember|EDT|women|bottle",
    ),
    (
        ("Ember (%s) EDT", "Ember [%s] EDT", "Ember {%s} EDT", "(%s) Ember EDT"),
        "U/u/ U /Unisex/Men & Women",
        "ember|EDT|unisex|bottle",
    ),
    (("Ember Men%ss EDT",), "'/`/\u2018/\u2019", "ember|EDT|men|bottle"),
    (("%s Ember EDT",), "men/mens/gents", "ember|EDT|men|bottle"),
    (("%s Ember EDT",), "women/womens/ladies", "ember|EDT|women|bottle"),
    (
        ("Ember EDP %s",),
        "set/sets/gift set/gift sets/giftset/g set/g s/gset",
        "ember|EDP|-|set",
    ),
    (
        ("Ember EDP %s",),
        "3.4 oz +/3.4 fl oz +/+ 3.4 oz/+ 3.4 fl oz/+ 3.4oz",
        "emberoz3.4|EDP|-|set",
    ),
    (("Ember EDP %s",), "10ml +/10 ml +/+ 10ml/+ 10 ml", "embers10|EDP|-|set"),
    # behind a number only the size after the plus tells the set
    (("Ember 24 %s",), "+ 0.3 oz/+ 0.3 fl oz", "ember24oz0.3|-|-|set"),
    (("Ember 24 %s",), "+ 10ml/+ 10 ml", "ember24s10|-|-|set"),
    # a word for the pack in front of the gender word
    (("%s Pour Homme EDT", "(%s) Homme EDT"), "tester", "homme|EDT|men|tester"),
    (("%s Pour Homme EDT", "%s - Homme EDT"), "sample", "homme|EDT|men|sample"),
    (("%s Pour Homme EDT", "%s Homme EDT"), "refill/refil", "homme|EDT|men|refill"),
    (
        ("%s Pour Homme EDT", "%s: Homme EDT"),
        "gift/set/sets/gift set/giftset/g set",
        "homme|EDT|men|set",
    ),
    # sales text behind the bar: its words, what it is called, whom it is for
    (
        ("Ember EDP | %s Perfume", "Ember EDP 9ml - %s Sweet Scent"),
        "luxury/niche/long/lasting/elegant/refreshing",
        "ember|EDP|-|bottle",
    ),
    (
        ("Ember EDP | %s Sweet Perfume", "Ember EDP 9ml - Luxury %s Scent"),
        "woody/aromatic/fruity/spicy/citrus/gourmand/chypre/musky/aquatic/fougere",
        "ember|EDP|-|bottle",
    ),
    (("Ember EDP | %s Woody Perfume",), "sweet", "ember|EDP|-|bottle"),
    (("Ember EDP - Luxury %s Woody Scent",), "for/and", "ember|EDP|-|bottle"),
    (("Ember EDP - Luxury %s",), "perfume/fragrance/scent", "ember|EDP|-|bottle"),
    (
        ("Ember EDT - Luxury %s Perfume", "Ember EDT - Woody Spicy Perfume for %s"),
        "men/man/mens/homme/hommes/him/gents/uomo/herren",
        "ember|EDT|men|bottle",
    ),
    (
        ("Ember EDT - Luxury %s Perfume", "Ember EDT - Woody Spicy Perfume for %s"),
        "women/woman/womens/femme/femmes/her/ladies/donna/damen",
        "ember|EDT|women|bottle",
    ),
    (
        ("Ember EDT - Luxury %s Perfume",),
        "unisex/Men & Women/Women and Men",
        "ember|EDT|unisex|bottle",
    ),
    (("Ember EDP %s",), "tester/tester with cap", "ember|EDP|-|tester"),
    (("Ember EDP %s",), "refill/refil", "ember|EDP|-|refill"),
    (
        ("Ember EDP %s",),
        "pack of 2/2 pack/2 packs/2pc/2 pcs/2 piece/2 pieces",
        "emberx2|EDP|-|multi",
    ),
    (
        ("Ember EDP %s",),
        "set of 2/gift set of 2/set 2 pcs/2 pcs set",
        "emberx2|EDP|-|set",
    ),
    (
        ("Ember %s",),
        "50g/50 g/50 gr/50 gm/50 gms/50 grm/50 grms/50 gram/50 grams",
        "ember50g|-|-|bottle",
    ),
)
#: these state the gender and stay in front of one other word
LEADING = (
    ("men", "man/homme/hommes/him/uomo/herren"),
    ("women", "woman/femme/femmes/her/donna/damen"),
)
#: these state the gender and always stay in the name
STAYING = (
    ("men", "lhomme/gentleman/gentlemen/male/masculine/masculin/lui"),
    ("women", "lady/female/feminine/feminin/elle"),
)
#: these say the kind of pack and stay in the name
KINDS = (
    ("set", "gift/gift box/coffret/kit/duo/trio"),
    (
        "sample",
        "vial/vials/samples/decant/decants/mini/minis/miniature/miniatures",
    ),
)
#: one kind of scent by itself stays too: a variety may be called so
KINDS_OF_SCENT = (
    "woody/aromatic/fruity/spicy/citrus/gourmand/chypre/musky/aquatic/fougere/sweet"
)
#: goods, formats and editions: alone in front they name no perfume
GOODS = (
    "hair/body/hand/mist/milk/lotion/cream/oil/shower/bath/gel/wash/soap/foam/balm/"
    "shave/shaving/aftershave/after shave/deodorant/deo/stick/roll/roll on/rollon/"
    "bottle/box/discovery/travel/size/limited/special/edition/collection"
)
#: these say nothing about the perfume either, but in front of a gender word they count
NAMELESS = "exclusive/private/premium/new/kids/pocket/paris/london/dubai"
#: one of these keeps the whole description in the name: a perfume may be called so
DESCRIBING = (
    "floral/oriental/fresh/premium/bold/new/pure/sensual/quality/intense/green/"
    "tropical/leather/oud/amber/musk/rose/vanilla/oil/mist/body/hair/noir/9/2025/"
    "parfumee"
)
GENERAL = (
    "oud/oudh/aoud/musk/amber/rose/vanilla/saffron/sandal/sandalwood/jasmine/leather/"
    "white/black/gold/silver/red/blue/bakhoor/dehn/attar/cologne"
)

#: two titles of one house that name one product
SAME = (
    ("Ember EDP 100ml", "Testhouse Ember Eau de Parfum 50 ml"),
    ("Ember for Men EDT 100ml", "Ember (M) Edt 100ml"),
    ("Ember EDP Intense 100ml", "Ember Intense EDP 50ml"),
    ("Ember &#8211; EDP 100ml", "Ember EDP"),
    ("Night Ember EDP", "NightEmber EDP"),
    ("Ember Pack of 2 EDP 100ml", "Ember EDP 100ml 2 pcs"),
    ("Ember One EDP", "Ember 1 EDP"),
    ("Tester - Ember EDP", "Ember EDP 100ml (Tester)"),
    ("Ember EDP 100ml by Testhouse", "Ember EDP 100ml"),
    ("L'Ember EDP", "LEmber EDP"),
    ("Ember L'Eau (M) Parfum", "Ember L'Eau - Parfum (M)"),
    ("Ember EDP for Men &#038; Women", "Ember EDP Unisex"),
    ("Ember Man EDP", "Ember Pour Homme EDP"),
    ("Uomo Ember Nine EDP", "Ember Nine Uomo EDP"),
    ("Ember & Ash EDP", "Ember and Ash EDP"),
    ("Ember Set (EDP 10ml + EDP 100ml)", "Ember Gift Set EDP 100ml + 10ml"),
    ("Ember EDP + Oil", "Ember EDP + Oil Gift Set"),
    ("Ember Parfum EDP", "Ember EDP Parfum 50ml"),
    ("Pour Homme Intense EDP", "Homme Intense EDP"),
    ("Ember Set 3.4 oz + 0.3 oz", "Ember Gift Set 0.3 fl oz + 3.4 fl oz"),
    ("Ember EDP 24 ml Pack", "Ember Eau de Parfum 24ml Pack"),
    # the key sees no price: a pack whose title does not say so reads as one bottle
    ("Ember 24 ML", "Ember 12ml"),
    ("Ember EDP 9ml | Luxury Woody Perfume for Men", "Ember for Men EDP 50ml"),
    ("Ember EDP - Sweet Spicy Scent", "Ember EDP - Elegant Fruity Perfume"),
    ("Pour Homme EDT - Ash Noir", "Homme EDT 50ml Ash Noir"),
    ("Pour Homme Shower Gel 200ml", "Shower Gel Pour Homme 50ml"),
    ("(Limited Edition) Pour Homme EDT", "Limited Edition Pour Homme EDT"),
    ("Women's Body Mist 200ml", "Body Mist for Women 50ml"),
    ("Pour Homme After Dark EDT", "After Dark Pour Homme EDT"),
    ("Uomo Deo Stick 75 g", "Uomo Deo Stick 75g"),
    ("EDP for Her - Ember", "Ember EDP for Her"),
    ("Collection Ember EDP - Luxury Woody Scent", "Collection Ember EDP"),
)

#: two titles of one house that name two products
APART = (
    ("Ember for Men EDT", "Ember for Women EDT"),
    ("Ember for Men EDT", "Ember EDT"),
    ("Ember EDP", "Ember EDT"),
    ("Ember EDP", "Ember Extrait de Parfum"),
    ("Ember EDP", "Ember"),
    ("Ember EDP", "Ember EDP Tester"),
    ("Ember EDP", "Ember EDP Gift Set"),
    ("Ember EDP", "Ember EDP Gift Pack"),
    ("Ember EDP", "Ember Refill EDP"),
    ("Ember EDP", "Ember Sample 2ml EDP"),
    ("Ember EDP 100ml", "Ember Pack of 2 EDP 100ml"),
    ("Ember Pack of 2 EDP", "Ember Pack of 3 EDP"),
    ("Ember Pack of 2 EDP", "Ember Gift Set of 2 EDP"),
    ("Ember Set (EDP 100ml + EDP 10ml)", "Ember Set (EDP 50ml + EDP 10ml)"),
    ("Ember Set (EDP 100ml + EDP 10ml)", "Ember Set (EDP 100ml + Lotion 10ml)"),
    ("Ember Hair Mist", "Ember Body Mist"),
    ("Ember EDP", "Ember Hair Mist"),
    ("Ember Oil 12ml", "Ember 100ml"),
    ("Ember Perfume + Oil", "Ember Perfume Oil"),
    ("Ember 100g Bukhoor", "Ember 50g Bukhoor"),
    ("Ember X EDP", "Ember V EDP"),
    ("Ember X EDP", "Ember EDP"),
    ("Lady E EDP", "Lady EDP"),
    ("R.E.M Ember EDP", "R.E Ember EDP"),
    ("Ember II EDP", "Ember III EDP"),
    ("Ember Eau de Parfum II 100ml", "Ember Eau de Parfum 100ml"),
    ("Ember 24 EDP", "Ember 25 EDP"),
    ("Ember 9PM EDP", "Ember 9AM EDP"),
    ("Ember EDP", "Ember Intense EDP"),
    ("Ember EDP", "Ember Limited Edition EDP"),
    ("Ember EDP", "New Ember EDP"),
    ("Ember EDT", "Ember Eau Fraiche EDT"),
    ("Ember EDP", "Ember L'Eau EDP"),
    ("Ember (M) Parfum", "Ember L'Eau (M) Parfum"),
    ("Ember (M) Parfum", "Ember Eau (M) de Parfum"),
    ("Ember (W) EDP", "Ember Eau de Femme Parfum"),
    ("Ember (M) EDP", "Ember Eau Pour Homme de Parfum"),
    ("Ember Eau Pour Homme Parfum", "Ember Eau Pour Homme de Parfum"),
    ("Ember Eau (M) de Colognes", "Embers EDC (M)"),
    ("Ember Eau (de Parfum + Nine)", "Ember Nine EDP"),
    ("Eau (de Parfum) Uomo Ember", "Ember EDP for Men"),
    ("Ember Eau (de Parfum M)", "Ember M EDP"),
    ("Ember EDP", "Ember L'Eau Parfum"),
    ("Ember Parfum", "Ember L'Eau Parfum"),
    ("Ember L'Eau EDP", "Ember L'Eau Parfum"),
    ("Ember L'Eau - Parfum", "Ember L'Eau Parfum"),
    ("Homme (M) Parfum", "Homme L'Eau (M) Parfum"),
    ("Ember (W) Eau de Parfum", "Ember L (W) Eau de Parfum"),
    ("Ember EDP", "Ember Le Parfum EDP"),
    ("Ember Noir EDP", "Noir Ember EDP"),
    ("Man EDT", "Pour Homme EDT"),
    ("Man Intense EDT", "Intense for Men EDT"),
    ("Her Ember EDP", "Ember for Women EDP"),
    ("Ember \u9999 EDP", "Ember \u6c34 EDP"),
    # the second reading of 24 Dec: each of these pairs had one key
    ("Ember Parfum EDP 100ml", "Ember Parfum EDT 100ml"),
    ("Ember EDP & EDT", "Ember Extrait EDP"),
    ("Ember 20ml - Perfume Oil", "Ember 100ml"),
    ("Ember 50ml, Hair Perfume", "Ember 100ml"),
    ("Ember EDP 100ml - Intense Perfume", "Ember EDP 100ml"),
    ("Ember EDP 100ml - Fresh Perfume", "Ember EDP 100ml"),
    ("Blend EDP - Ember Perfume 50ml", "Blend EDP - Cedar Perfume 50ml"),
    ("Ember Set EDP, Perfume + Lotion", "Ember Set EDP, Perfume + Shower Gel"),
    ("Men 100ml - Ember Fragrance", "Men 100ml - Cedar Fragrance"),
    ("Ember EDP Gift for Her", "Ember EDP for Women Gift Set"),
    ("Pour Homme Intense EDP", "Intense for Men EDP"),
    ("For Her Intense EDP", "Intense for Her EDP"),
    ("Ember Set EDP 3.4 oz + 0.3 oz", "Ember Set EDP 1.7 oz + 0.3 oz"),
    ("Ember EDP 24 ml Pack", "Ember EDP 24ml"),
    # a name that is only a gender word keeps it in front of a description
    ("Pour Homme EDP - Woody Spicy Perfume", "Uomo EDP - Woody Spicy Perfume"),
    ("Pour Homme EDP - Ash Noir Perfume", "Uomo EDP - Ash Noir Perfume"),
    ("Pour Homme EDP - Ash Noir Perfume", "Ash Noir EDP for Men"),
    ("Man Intense EDP - Ash Noir", "Homme Intense EDP - Ash Noir"),
    ("Her EDP 9ml + Shower Gel", "Femme EDP 9ml + Shower Gel"),
    ("Pour Homme EDP - Luxury Woody Perfume", "Pour Homme EDP - Luxury Spicy Perfume"),
    ("Oud EDP - Luxury Woody Perfume", "Oud EDP - Luxury Spicy Perfume"),
    ("Hair Mist EDP - Luxury Woody Scent", "Hair Mist EDP - Luxury Fruity Scent"),
    (
        "Discovery Set EDP - Luxury Woody Scent",
        "Discovery Set EDP - Luxury Sweet Scent",
    ),
    ("Ember Collection EDP - Luxury Woody Scent", "Ember Collection EDP"),
    ("Ember Line EDP - Luxury Woody Scent", "Ember Line EDP - Luxury Spicy Scent"),
    ("Ember Series EDP - Luxury Woody Scent", "Ember Series EDP - Luxury Scent"),
    ("Ember EDP - Citrus Perfume", "Ember EDP"),
    ("Pour Homme Limited Edition EDT", "Uomo Limited Edition EDT"),
    ("Pour Homme Shower Gel 200ml", "Uomo Shower Gel 200ml"),
    ("Shower Gel Pour Homme 200ml", "Shower Gel Uomo 200ml"),
    ("Limited Edition Pour Homme EDT", "Limited Edition Uomo EDT"),
    ("(Limited Edition) Pour Homme EDT", "(Limited Edition) Uomo EDT"),
    ("Man Ember Deo Stick 75 g", "Homme Ember Deo Stick 75 g"),
    ("EDP for Her 9ml + Body Lotion", "Her EDP 9ml + Body Lotion"),
    ("Tester EDP for Her - Ember", "Her Ember EDP Tester"),
    ("Man Ember Shower Gel 200ml", "Homme Ember Shower Gel 200ml"),
    ("Ember EDP - Luxury Woody Perfume", "Ember Woody EDP"),
    ("Ember EDP - Luxury Perfume", "Ember EDT - Luxury Perfume"),
)

REFUSED = (
    (None, "Ember EDP", "not_text"),
    (TH, None, "not_text"),
    (7, "Ember EDP", "not_text"),
    (TH, b"Ember EDP", "not_text"),
    ("", "Ember EDP", "placeholder"),
    ("N/A", "Ember EDP", "placeholder"),
    ("Unknown Brand", "Ember EDP", "placeholder"),
    (TH, "Unknown Product", "placeholder"),
    (TH, "Ember \u0639\u0637\u0631 EDP", "non_latin_title"),
    (TH, "Ember \u0751 EDP", "non_latin_title"),
    (TH, "Ember EDP \u0644\u0644\u0631\u062c\u0627\u0644", "non_latin_title"),
    ("\u0639\u0637\u0631 Works", "Ember EDP", "non_latin_title"),
    ("New Packaging", "Ember EDP", "no_house"),
    (TH, "Testhouse EDP 100ml", "no_core"),
    # ... as "EDT Pour Homme" does not: it is not "Pour Homme EDT"
    (TH, "Testhouse L'Eau (Pour Homme) de Toilette", "no_core"),
    (TH, "Tester Testhouse Eau (Femme) de Parfum", "no_core"),
    # a number glued to a strength in two pieces, wherever that strength stands
    (TH, "Ember Eau (M) de Parfum, Eau (M) de Cologne24", "no_core"),
    (TH, "Perfume Spray 100ml", "no_core"),
    (TH, "Oud 100ml", "no_core"),
    # a gender word names the perfume only where it opens the title
    (TH, "EDP for Women 100ml", "no_core"),
    (TH, "Tester for Men EDT 100ml", "no_core"),
    (TH, "Tester Men's EDT 100ml", "no_core"),
    (TH, "Gift Set Men EDT 9ml + 5ml", "no_core"),
    (TH, "Tester EDT Man 100ml", "no_core"),
    (TH, "Perfume for Men 100ml", "no_core"),
    (TH, "EDP Women 100ml", "no_core"),
    (TH, "100ml Pour Homme", "no_core"),
    (TH, "Testhouse for Men EDT", "no_core"),
    (TH, "Set (EDT 100ml + 20ml Men)", "no_core"),
)

#: spellings the other two lists join to a house and this table keeps apart from it
KEPT_APART = {
    # a line of the house, not another spelling of it
    "Emporio Armani": "Armani",
    # also the name of a perfume of that house
    "ch": "Carolina Herrera",
    # the blind review of the table could not confirm these two
    "mj": "Marc Jacobs",
    "tf": "Tom Ford",
}
#: the table of houses as it was reviewed, frozen with the version
TABLE_SHA256 = "3a185f5b34d1c0ca820965cffd8145943bec3b5079cfee60151a9c5c0092a703"


def _mod():
    """The module, imported inside the row: a missing one is an AssertionError."""
    spec = importlib.util.find_spec(MODULE)
    assert spec is not None, MODULE_REL + " is missing (CK2b-K3 not built)"
    return importlib.import_module(MODULE)


def _key(mod, brand, title):
    return mod.store_product_key(mod.parse_listing(brand, title))


def _house(mod, brand):
    parsed = mod.parse_listing(brand, "Ember Nine EDP")
    assert parsed.ok, brand
    return parsed.house


def _fits_058(key, prefix):
    """Migration 058's checks on a keyed row."""
    return (
        14 <= len(prefix) <= len(key) <= 512
        and prefix.startswith("fragrances|")
        and key.startswith(prefix + "|")
    )


@pytest.mark.parametrize("brand, title, tail", GOLDEN)
def test_ck2b_k3_01_golden(brand, title, tail):
    mod = _mod()
    parsed = mod.parse_listing(brand, title)
    assert parsed.ok and parsed.reason is None
    key = mod.store_product_key(parsed)
    assert key == "fragrances|" + tail
    assert mod.store_key_prefix(parsed) == "|".join(key.split("|")[:3])


@pytest.mark.parametrize("brand, title, tail", GOLDEN)
def test_ck2b_k3_02_case_and_spaces_do_not_matter(brand, title, tail):
    mod = _mod()
    if "&eacute;" not in title:  # this code of html has small letters only
        assert _key(mod, brand.upper(), title.upper()) == "fragrances|" + tail
    spaced = "  " + title.replace(" ", " \u00a0 ") + "\n"
    assert _key(mod, brand, spaced) == "fragrances|" + tail


@pytest.mark.parametrize("titles, words, tail", WORDS)
def test_ck2b_k3_02b_every_word_of_the_rules(titles, words, tail):
    mod = _mod()
    for title in titles:
        for word in words.split("/"):
            assert _key(mod, TH, title % word) == "fragrances|testhouse|" + tail, word


@pytest.mark.parametrize("gender, words", LEADING)
def test_ck2b_k3_02c_a_gender_word_in_front(gender, words):
    mod = _mod()
    for word in words.split("/"):
        tail = "%sember|EDT|%s|bottle" % (word, gender)
        assert _key(mod, TH, word + " Ember EDT") == "fragrances|testhouse|" + tail
        tail = "embernine|EDT|%s|bottle" % gender
        assert _key(mod, TH, word + " Ember Nine EDT") == "fragrances|testhouse|" + tail


@pytest.mark.parametrize("gender, words", STAYING)
def test_ck2b_k3_02f_a_gender_word_that_stays(gender, words):
    mod = _mod()
    for word in words.split("/"):
        for title, name in (("Ember %s EDT", "ember" + word), ("%s EDT", word)):
            tail = "%s|EDT|%s|bottle" % (name, gender)
            assert _key(mod, TH, title % word) == "fragrances|testhouse|" + tail


@pytest.mark.parametrize("kind, words", KINDS)
def test_ck2b_k3_02d_words_of_a_kind_that_stay(kind, words):
    mod = _mod()
    for word in words.split("/"):
        stays = word.replace(" ", "").replace("gift", "")
        tail = "ember%s|EDP|-|%s" % (stays, kind)
        assert _key(mod, TH, "Ember EDP " + word) == "fragrances|testhouse|" + tail
        tail = "homme%s|EDT|men|%s" % (stays, kind)
        title = word + " Pour Homme EDT"  # it is passed over
        assert _key(mod, TH, title) == "fragrances|testhouse|" + tail, word


def test_ck2b_k3_02e_a_general_word_alone():
    mod = _mod()
    for word in GENERAL.split("/"):
        assert mod.parse_listing(TH, word + " 100ml").reason == "no_core", word
        assert _key(mod, TH, word + " EDP") is not None, word
        assert _key(mod, TH, word + " Ember") is not None, word


def test_ck2b_k3_02g_a_description_stays():
    mod = _mod()
    for word in DESCRIBING.split("/"):
        for title in ("Ember EDP - Luxury %s Perfume", "Ember EDP | Luxury Scent %s"):
            name = "".join(title.lower().replace("perfume", "").split()[3:]) % word
            tail = "ember%s|EDP|-|bottle" % name
            assert _key(mod, TH, title % word) == "fragrances|testhouse|" + tail, word


def test_ck2b_k3_02h_one_kind_of_scent_stays():
    mod = _mod()
    for word in KINDS_OF_SCENT.split("/"):
        for title in ("Ember EDP | %s Perfume", "Ember EDP 9ml - Perfume for Men %s"):
            tail = "ember%s|EDP|%s|bottle" % (word, "men" if "Men" in title else "-")
            assert _key(mod, TH, title % word) == "fragrances|testhouse|" + tail, word


def test_ck2b_k3_02i_goods_and_editions_name_no_perfume():
    mod = _mod()
    for word in GOODS.split("/"):
        for title, tail in (
            ("Uomo Noir %s EDT", "uomonoir%s|EDT|men|bottle"),
            ("%s Uomo Noir EDT", "uomo%snoir|EDT|men|bottle"),
            ("%s EDT - Luxury Perfume", "%sluxury|EDT|-|bottle"),
        ):
            key = "fragrances|testhouse|" + tail % word.replace(" ", "")
            assert _key(mod, TH, title % word) == key, word
    for word in NAMELESS.split("/"):
        tail = "%sluxury|EDT|-|bottle" % word
        title = word + " EDT - Luxury Perfume"
        assert _key(mod, TH, title) == "fragrances|testhouse|" + tail, word
        tail = "%sember|EDT|men|bottle" % word
        title = word + " Uomo Ember EDT"
        assert _key(mod, TH, title) == "fragrances|testhouse|" + tail, word


@pytest.mark.parametrize("one, other", SAME)
def test_ck2b_k3_03_same_product(one, other):
    mod = _mod()
    assert _key(mod, TH, one) is not None
    assert _key(mod, TH, one) == _key(mod, TH, other)


@pytest.mark.parametrize("one, other", APART)
def test_ck2b_k3_04_two_products(one, other):
    mod = _mod()
    keys = {_key(mod, TH, one), _key(mod, TH, other)}
    assert None not in keys and len(keys) == 2


@pytest.mark.parametrize(
    "inside",
    ("(M)", "[W]", "(F)", "(U)", "(M) (W)", "-", "|", "100ml", "(100 ml)", "3.4 oz")
    + ("3.4 fl oz", "(Men)", "(For Women)", "[Pour Homme]", "Unisex", "(For Unisex)")
    + ("(Men & Women)", "(For Men and Women)", "(M) 50ml", "for Unisex"),
)
def test_ck2b_k3_04c_a_strength_in_two_pieces(inside):
    """ "Eau (M) de Parfum" and "Eau de (M) Parfum" read as "Eau de Parfum (M)"."""
    mod = _mod()
    for name in ("Ember", "Nine Ember", "Ember Le Parfum"):
        for eau, kind, strength in (
            ("Eau", "Parfum", "EDP"),
            ("Eue", "Parfum", "EDP"),
            ("Eua", "Perfume", "EDP"),
            ("L'Eau", "Parfum", "EDP"),
            ("L Eau", "Parfum", "EDP"),
            ("Eau", "Toilette", "EDT"),
            ("L'Eau", "Toilette", "EDT"),
            ("Eau", "Toiette", "EDT"),
            ("Eau", "Toiet", "EDT"),
            ("Eau", "Toillete", "EDT"),
            ("Eau", "Cologne", "EDC"),
        ):
            whole = mod.parse_listing(TH, "%s Eau de %s %s" % (name, kind, inside))
            assert whole.ok and whole.strength == strength
            for title in ("%s %s %s de %s", "%s %s de %s %s", "%s %s du %s %s"):
                title %= (name, eau, inside, kind)
                assert mod.parse_listing(TH, title) == whole, title


@pytest.mark.parametrize(
    "word",
    ("Colognes", "Cologne's", "Cologned", "Cologneade", "Toilettes", "Toile")
    + ("Parfumerie", "Perfumes", "Toiettes"),
)
def test_ck2b_k3_04f_the_last_word_is_read_whole(word):
    """However it goes on: what stands in front of it reads as standing behind it."""
    mod = _mod()
    for name in ("", "Ember "):
        for inside in "(M)/[W]/-/50ml/(50ml)/3.4 oz/Unisex/(For Her)".split("/"):
            whole = mod.parse_listing(TH, "%sEau de %s %s" % (name, word, inside))
            assert whole.ok, (name, word, inside)
            for form in ("%sEau %s de %s", "%sEau de %s %s", "%sEua %s du %s"):
                title = form % (name, inside, word)
                read = mod.parse_listing(TH, title)
                assert read == whole, (title, mod.store_product_key(read))


@pytest.mark.parametrize(
    "word",
    ("Cologne24", "Cologne3.4oz", "Parfum3.4oz", "Toilette3.4oz", "Cologne3.4 oz")
    + ("Parfum3.4 oz", "Toilette3.4 oz", "Parfum3.4 fl oz", "Parfum3.4fl oz")
    + ("Cologne3.4 gm", "Toilette3.4 mlml", "Cologne\u04393.4 ml", "Parfum3.4 ozone")
    + ("Parfum\u0662\u0664", "Perfumex2", "Cologne100"),
)
def test_ck2b_k3_04g_a_number_glued_to_the_last_word(word):
    """With something inside, nothing says where its size ends: such a title gets no key."""
    mod = _mod()
    for inside in "(M)/[W]/-/50ml/3.4 oz/Unisex/(For Her)/Her/Homme/M/for/(".split("/"):
        for form in ("Eau %s de %s", "Eau de %s %s", "L'Eau %s du %s", "Eau %s %s"):
            for title in (form % (inside, word), "Ember " + form % (inside, word)):
                parsed = mod.parse_listing(TH, title)
                read = (parsed.ok, parsed.reason, mod.store_product_key(parsed))
                assert read == (False, "no_core", None), title


def test_ck2b_k3_04h_a_torn_size_meets_no_other_perfume():
    mod = _mod()
    other = "fragrances|testhouse|embereauparfum3.4gm|-|-|bottle"
    assert _key(mod, TH, "Ember Eau de Parfum3.4 g M") == other
    torn = _key(mod, TH, "Ember Eau 50ml de Parfum3.4 gm")
    assert torn is None, torn


def test_ck2b_k3_04e_a_long_row_of_brackets_is_read():
    """Nothing to go back over: the reading ends, whatever stands behind the "Eau"."""
    mod = _mod()
    for inside in (
        "(Unisex) ",
        "(For Men and Women) ",
        "( ",
        "1 ml ",
        "de ",
        "for (M) ",
    ):
        title = ("Ember Eau " + inside * 100)[: mod.MAX_TEXT_LEN - 5] + "Nine"
        parsed = mod.parse_listing(TH, title)
        assert parsed.ok and not parsed.too_long, (inside, parsed.reason)
        assert parsed.strength is None, inside


@pytest.mark.parametrize("word", ("Femme", "Her", "for Her", "Pour Homme", "M"))
def test_ck2b_k3_04d_a_word_inside_may_be_the_name(word):
    """ "Eau de Femme" can be a perfume: its listing never gets the key of another one."""
    mod = _mod()
    key = lambda title: mod.store_product_key(
        mod.parse_listing(TH, title)
    )  # noqa: E731
    others = {
        key(title % word)
        for title in ("Ember %s EDP", "Ember %s Parfum", "Ember Eau %s EDP")
        + ("Ember Eau %s Parfum", "Ember L'Eau %s Parfum")
    }
    assert None not in others
    for eau in ("Eau", "Eue", "L'Eau", "L Eau"):
        for de in ("de", "di", "du"):
            title = "Ember %s %s %s Parfum" % (eau, word, de)
            assert mod.parse_listing(TH, title).strength == "EDP+Parfum", title
            assert key(title) not in others, title


@pytest.mark.parametrize(
    "letter, gender",
    (("(M)", "men"), ("(W)", "women"), ("(F)", "women"), ("[U]", "unisex")),
)
def test_ck2b_k3_04b_a_letter_leaves_the_name_whole(letter, gender):
    """In "Name (M) strength", whatever the last word of the name is, it stays in it."""
    mod = _mod()
    said = (
        ("Parfum", "Parfum"),
        ("Eau de Parfum", "EDP"),
        ("Eue De Parfum", "EDP"),
        ("Eau Parfum", "EDP"),
        ("EDP", "EDP"),
        ("Eau de Toilette", "EDT"),
        ("EDT", "EDT"),
        ("Eau de Cologne", "EDC"),
        ("Extrait de Parfum", "Extrait"),
    )
    for last in "L'Eau/L Eau/Eau/L/Le/X/Intense".split("/"):
        name = "ember" + re.sub("[' ]", "", last).lower()
        for words, strength in said:
            title = "Ember %s %s %s 100ml" % (last, letter, words)
            parsed = mod.parse_listing(TH, title)
            read = (parsed.name, parsed.strength, parsed.gender)
            assert read == (name, strength, gender), title


@pytest.mark.parametrize("brand, title, reason", REFUSED)
def test_ck2b_k3_05_refusals(brand, title, reason):
    mod = _mod()
    parsed = mod.parse_listing(brand, title)
    assert (parsed.ok, parsed.reason) == (False, reason)
    assert reason in mod.REASONS
    assert mod.store_product_key(parsed) is None
    assert mod.store_key_prefix(parsed) is None


@pytest.mark.parametrize(
    "title, signal",
    (
        ("Ember Nine EDP \u2013 by Otherhouse Works", "maker"),
        ("Ember Nine EDP, by Otherhouse Works", "maker"),
        ("Ember Nine EDP inspired by Otherhouse", "words"),
        ("Ember Nine Dupe EDP", "words"),
        ("Our Version of Ember Nine EDP", "words"),
    ),
)
def test_ck2b_k3_06_a_copy_gets_no_key(title, signal):
    mod = _mod()
    parsed = mod.parse_listing(TH, title)
    assert parsed.ok and parsed.copy_signal == signal
    assert mod.store_product_key(parsed) is None
    assert mod.store_key_prefix(parsed) is None


@pytest.mark.parametrize(
    "brand, title",
    ((TH, "Ember " * 90), ("T" * 600, "Ember EDP"), ("T" * 300, "E" * 300)),
)
def test_ck2b_k3_07_too_long(brand, title):
    mod = _mod()
    parsed = mod.parse_listing(brand, title)
    assert parsed.ok and parsed.copy_signal is None
    assert mod.store_product_key(parsed) is None
    assert mod.store_key_prefix(parsed) is None


def test_ck2b_k3_07b_the_longest_text_and_the_longest_key():
    mod = _mod()
    assert _key(mod, TH, "Ember EDP".ljust(512)) is not None
    assert _key(mod, TH, "Ember EDP".ljust(513)) is None
    assert len(_key(mod, TH, "E" * 480)) == 512
    assert _key(mod, TH, "E" * 481) is None


def test_ck2b_k3_08_any_text_gives_a_valid_answer():
    mod = _mod()
    rng = random.Random(58)
    pieces = (
        "Ember", "nine", "EDP", "eau de parfum", "ml", "100", "7,5", "2 pcs", "set",
        "for men", "(W)", "tester", "+", "|", "-", "\u2013", ".", "'", "&amp;", "&#",
        "\u00e9", "\u00df", "\u0301", "\u200b", "\u0660", "\x00", "\ud800",
        "\U0001f339", TH, " ", "  ", "/", "_", "*", "(", ")", "]", "oz", "g", "one",
    )  # fmt: skip
    for _ in range(3000):
        brand = "".join(rng.choices(pieces, k=rng.randint(1, 3)))
        title = rng.choice(("", " ")).join(rng.choices(pieces, k=rng.randint(1, 12)))
        parsed = mod.parse_listing(brand, title)
        key, prefix = mod.store_product_key(parsed), mod.store_key_prefix(parsed)
        assert parsed.reason != "fault", (brand, title)
        assert parsed.ok == (parsed.reason is None)
        assert (key is None) == (prefix is None)
        assert key is None or _fits_058(key, prefix), (brand, title)
        assert key is None or key.count("|") == 5, (brand, title)


def test_ck2b_k3_09_a_fault_is_a_reason(monkeypatch):
    mod = _mod()

    def broken(*_args):
        raise RecursionError("ck2b-k3")

    monkeypatch.setattr(mod, "_strength", broken)
    parsed = mod.parse_listing(TH, "Ember Nine EDP")
    assert (parsed.ok, parsed.reason) == (False, "fault")


def test_ck2b_k3_10_version_and_words_of_058():
    mod = _mod()
    sql = (ROOT / MIG_REL).read_text(encoding="utf-8")
    pattern = re.search(r"key_version ~ '([^']+)'", sql).group(1)
    assert mod.KEY_VERSION == "k3" and re.fullmatch(pattern, mod.KEY_VERSION)
    outcomes = re.search(r"outcome IN \(([^)]*)\)", sql).group(1)
    words = tuple(re.findall(r"'([a-z_]+)'", outcomes))
    assert words == ("keyed", "copy_waits", "too_long") + tuple(mod.REASONS)


def test_ck2b_k3_11_pure_module():
    _mod()
    data = (ROOT / MODULE_REL).read_bytes().replace(b"\r\n", b"\n")
    assert b"\r" not in data and all(byte < 128 for byte in data)
    tree = ast.parse(data)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imports |= {"%s.%s" % (node.module, alias.name) for alias in node.names}
    used = {name for name in imports if not name.startswith(("typing.", "__future__."))}
    assert used == {
        "re",
        "dataclasses.dataclass",
        "app.services.kb_parse",
        "app.services.kb_text_clean.key_text",
    }
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert not called & {"open", "print", "input", "eval", "exec", "__import__"}


def test_ck2b_k3_12_table_of_houses():
    mod = _mod()
    table = (*mod._HOUSES.items(), *mod._LINES.items())
    rows = ["%s=%s" % (house, ",".join(row)) for house, row in table]
    now = hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()
    assert (
        now == TABLE_SHA256
    ), "the table changed: a new KEY_VERSION and a new backfill"
    spellings = [other for others in mod._HOUSES.values() for other in others]
    assert len(spellings) == len(set(spellings)), "one spelling in two rows"
    assert not set(spellings) & set(mod._HOUSES), "a house that is also a spelling"
    for house, others in mod._HOUSES.items():
        assert others, house
        for text in (house, *others):
            assert re.fullmatch("[a-z0-9]+", text), text
            assert _house(mod, text) == house
            title = text + " Ember Nine EDP"
            assert mod.parse_listing(house, title).name == "embernine", text


def _drift(text):
    return (
        "%r names one house in the other list and another one in kb_store_key._HOUSES. "
        "Add it there with a new KEY_VERSION and a new backfill, or add it to "
        "KEPT_APART in this file and say why." % text
    )


def test_ck2b_k3_13_no_drift_from_the_readers_list():
    """A spelling the reader joins to a house is that house in the key too."""
    mod = _mod()
    reader = json.loads((ROOT / READER_REL).read_text(encoding="utf-8"))
    assert reader["spellings"] and reader["houses"]
    for row in reader["spellings"]:
        if row["term"] not in KEPT_APART:
            assert _house(mod, row["term"]) == _house(mod, row["house"]), _drift(
                row["term"]
            )
    houses = {}
    for row in reader["houses"]:
        houses.setdefault(_house(mod, row["house"]), set()).add(row["house"])
    joined = [names for names in houses.values() if len(names) > 1]
    assert joined == [], "two houses of the reader are one house in the key"


def test_ck2b_k3_14_no_drift_from_the_alias_table():
    """The alias groups of kb_parse, which follow today's price matching."""
    mod = _mod()
    for _canonical, runs in mod.kb_parse.ALIAS_TABLE:
        texts = [" ".join(run) for run in runs]
        for text in texts:
            if text.title() not in KEPT_APART and text not in KEPT_APART:
                assert _house(mod, text) == _house(mod, texts[0]), _drift(text)


def test_ck2b_k3_15_kept_apart_is_apart():
    """An exception that no longer holds leaves the list."""
    mod = _mod()
    for spelling, house in KEPT_APART.items():
        assert _house(mod, spelling) != _house(mod, house), spelling


#: row 16 reads titles made of these texts alone: no table above goes in, so that a new
#: row there does not move the digest. Every word of the rules is written out once more.
MADE_WORDS = (
    "men/man/mens/homme/hommes/him/gents/uomo/herren/women/woman/womens/femme/femmes/"
    "her/ladies/donna/damen/lhomme/gentleman/gentlemen/male/masculine/masculin/lui/"
    "lady/female/feminine/feminin/elle/unisex/(M)/[W]/{F}/(U)/M/l homme/l hommes/"
    "p homme/p hommes/p femme/pour/for/the/and/by/de/spray/sp/spy/vapo/vaporisateur/"
    "parfum/parfums/perfume/perfumes/fragrance/fragrances/scent/refillable/refill/"
    "refil/pack/packs/tester/sample/samples/vial/vials/decant/decants/mini/minis/"
    "miniature/miniatures/set/sets/gift/gift for/giftset/g set/g s/gset/coffret/kit/"
    "duo/trio/pc/pcs/piece/pieces/pack of 2/set of 2/hair/body/hand/mist/milk/lotion/"
    "cream/oil/shower/bath/gel/wash/soap/foam/balm/shave/after shave/aftershave/"
    "shaving/deodorant/deo/stick/roll/roll on/rollon/bottle/box/discovery/travel/size/"
    "limited/special/edition/collection/line/series/luxury/niche/long/lasting/elegant/"
    "refreshing/woody/aromatic/fruity/spicy/citrus/gourmand/chypre/musky/aquatic/"
    "fougere/sweet/oud/oudh/aoud/musk/amber/rose/vanilla/saffron/sandal/sandalwood/"
    "jasmine/leather/white/black/gold/silver/red/blue/bakhoor/dehn/attar/cologne/"
    "exclusive/private/premium/new/kids/pocket/paris/london/dubai/floral/ash/one/9/"
    "g/gr/gm/gms/grm/grms/gram/grams/ml/mlml/oz/fl oz/ml pack/ml +/oz +/+ 3 ml/"
    "+ 3 fl oz/+ 3 oz/+ oil/) + oil/- oil/, oil/; oil/_ oil/women9ml/with cap/"
    "without cap/w cap/w o cap/packing/packaging/new packing/new packaging/"
    "natural spray/natural vapo/spray natural/edp/ledp/edpv/e.d.p./edt/ledt/edtv/"
    "e.d.t./edc/e.d.c./edp v 9ml/edt s 9ml/edc ns 9ml/extrait ts 9ml/parfum v 9ml/"
    "toilette ts 9ml/edpash/edtion/oudedp/oudeau de parfum/oudeau de toilette/"
    "no5edt/parfumfor men/parfumnatural/le parfum/extrait/extrait de parfum/"
    "eue de parfum/eau du parfum/eau di parfum/eau de parum/eau de perfum/"
    "eau de parfums/eau de parfume/l'eau de parfum/l eau de parfum/eau parfum/"
    "l'eau parfum/bleau parfum/eau de toilette/eau de toilet/eau de toilete/"
    "eau de toillete/eau de toiette/l'eau de toilette/eau de cologne/l (W) edp/"
    "l'eau (M) parfum/leau (M)(W) parfum/l (F) eau de toilette/"
    "eue (M) de parfum/l eau de (M) parfum/"
    "eau (M) di toilette/+ 9ml/2pcs/9ml pack/unisex scent/"
    "scent for men/scent and"
)
MADE_TITLES = (
    "Ember %s EDT",
    "%s Ember EDT",
    "%s Uomo Noir EDT",
    "Uomo Noir %s EDT",
    "%s 100ml",
    "%s EDT - Luxury Perfume",
    "Ember %s EDP - Luxury Scent",
    "Ember EDP | Luxury %s",
    "Ember EDP | %s Woody Scent",
    "Ember 2 %s",
)
#: something inside a strength, between its first word and its last
MADE_INSIDE = (
    "(M)/[W]/(U)/(M) (W)/-/|/50ml/(50 ml)/3.4 oz/3.4 fl oz/Unisex/(For Her)/for/and/"
    "Pour Homme/Her/M/(/)/(M) (/(50ml/((M)/Testhouse/(M) Testhouse/Nine"
)
MADE_KINDS = (
    "Parfum/Parfums/Perfumes/Parum/Parfumerie/Parfum3.4oz/Toilette/Toilettes/Toile/"
    "Toilette3.4oz/Cologne/Colognes/Cologne's/Cologne24/Cologne3.4oz"
)
#: other houses, and the bounds of a text and of a key
MADE_LISTINGS = (
    ("Christian Dior", "Dior Ember EDT"),
    ("Dior", "Nine Eau d'Dior Parfum"),
    ("Arabiyat", "Prestige Ember EDP"),
    ("Test, Works", "Test (Works) d'TestWorks Ember"),
    (PTH, "Ember L'Eau (M) de Parfum Testhouse"),
    (TH, "Exclusive Testhouse Ember EDP"),
    (TH, "Uomo 9 g Ash Noir"),
    (TH, "Uomo 9gm Ash Noir"),
    (TH, "Ember EDP - by Otherhouse Works"),
    (TH, "Unknown Product"),
    (TH, "Ember EDP 7,5ml + 1,000 ml Set"),
    (TH, "Emb\u00e9r &amp; N\u00b0 5 \u2013 EDP \uff11\uff10\uff4d\uff4c"),
    (TH, "Ember EDP".ljust(512)),
    (TH, "Ember EDP".ljust(513)),
    (TH, "E" * 480),
    (TH, "E" * 481),
    ("Dtesthouse", "Nine Eau Dtesthouse Parfum"),
    (TH, "(Ember Eau) (de Parfum + Nine)"),
    (TH, "Eau (de Parfum) Uomo Ember"),
    (TH, "Ember Eau (de Parfum M)"),
    (TH, "(Ember Eau 24ml) de Parfum Pack"),
    (TH, "Ember Eau 50ml de Parfum3.4 gm"),
    (TH, "Ember Eau (M) de Toiette"),
)


def _made_listings():
    for title in MADE_TITLES:
        for word in MADE_WORDS.split("/"):
            yield TH, title % word
    for eau in ("Eau", "Eua", "L'Eau"):
        for kind in MADE_KINDS.split("/"):
            for inside in MADE_INSIDE.split("/"):
                yield TH, "Ember %s %s de %s" % (eau, inside, kind)
                yield TH, "Ember %s du %s %s + Oil)" % (eau, inside, kind)
            for house in ("de Testhouse", "d'Testhouse", "(M) d'Testhouse"):
                yield TH, "Nine %s %s %s" % (eau, house, kind)
    yield from MADE_LISTINGS


def _reading(mod):
    """How many listings were read, and one digest of each one's key or why it has none."""
    lines = []
    for brand, title in _made_listings():
        parsed = mod.parse_listing(brand, title)
        key = mod.store_product_key(parsed)
        why = parsed.reason or parsed.copy_signal or "too_long"
        lines.append("%s=%s=%s" % (brand, title, key or why))
    return len(lines), hashlib.sha256("\n".join(lines).encode()).hexdigest()


#: what row 16 reads under each version word: the number of listings and the digest.
#: From the first stored key on, a change of the reading is a new word with a new entry.
READING = {
    "k3": (
        5168,
        "100a0833f21c2865bc3945fbc97cbb5588ccccaf651650bd6972f095322c0ec1",
    ),
}


def test_ck2b_k3_16_a_changed_reading_is_seen():
    """A changed reading of one of these listings moves the digest. The houses are
    row 12's."""
    mod = _mod()
    read = _reading(mod)
    assert READING.get(mod.KEY_VERSION) == read, (
        "%r is what %r reads now: from the first stored key on, a changed reading is a "
        "new KEY_VERSION and a new run of the backfill" % (read, mod.KEY_VERSION)
    )
