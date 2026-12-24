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

#: brand, title, the key after "fragrances|". The key is frozen: a row that changes here
#: means a new KEY_VERSION and a new run of the backfill, never a new expectation.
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
    (TH, "Pour EDT Homme Ember", "testhouse|hommeember|EDT|men|bottle"),
    (TH, "Uomo for Men EDT", "testhouse|uomo|EDT|men|bottle"),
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
    # nothing is cut off as a shop's description: goods or the name may stand there
    (TH, "Ember EDP | Luxury Perfume", "testhouse|emberluxury|EDP|-|bottle"),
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
        "Eau de Parfume/Eau de Perfume/L'Eau de Parfum/L Eau de Parfum/L'Eau Parfum/"
        "L Eau Parfum",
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
    (TH, "Perfume Spray 100ml", "no_core"),
    (TH, "Oud 100ml", "no_core"),
    # a gender word names the perfume only where it opens the title
    (TH, "EDP for Women 100ml", "no_core"),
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
        tail = "ember%s|EDP|-|%s" % (word.replace(" ", "").replace("gift", ""), kind)
        assert _key(mod, TH, "Ember EDP " + word) == "fragrances|testhouse|" + tail


def test_ck2b_k3_02e_a_general_word_alone():
    mod = _mod()
    for word in GENERAL.split("/"):
        assert mod.parse_listing(TH, word + " 100ml").reason == "no_core", word
        assert _key(mod, TH, word + " EDP") is not None, word
        assert _key(mod, TH, word + " Ember") is not None, word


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
