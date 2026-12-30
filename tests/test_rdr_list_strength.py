"""LIST-STRENGTH: a listing whose title names no strength takes the one its shop's own attribute list states, and only
where the title of the product row that it would join says the same and nothing speaks against it. Every house and
perfume here is invented."""

import itertools
import json
import logging
import sys

import pytest

from app.services import kb_service
from app.services.kb_key_join import KeyJoin
from scripts import feed_list_strength as fls
from tests import test_ck2b_p2_5_hook as filing
from tests import test_rdr_text_read as text_rows
from tests import test_s81_d09_feed_walker as d09

ONE, TWO, SHOPIFY = (
    "list-one.example.com",
    "list-two.example.com",
    "list-three.example.com",
)
HOUSE = "Maison Corvane"
NAME = "Maison Corvane Ember Quill"
SILENT, EDP = NAME + " 100ml", NAME + " EDP 50ml"
MEN, WOMEN = NAME + " (M) 100ml", NAME + " (W) 100ml"
WRITTEN = {
    "EDP": "Eau de Parfum",
    "EDT": "Eau de Toilette",
    "EDC": "Eau de Cologne",
    "Extrait": "Extrait de Parfum",
    "Parfum": "Parfum",
}
ARABIC = "".join(map(chr, (1605, 1575, 1569, 32, 1593, 1591, 1585)))
WORDS = (
    "confirmed alone row_gender list_none no_name other_kind version_word both_genders other_strength error"
).split()


def row(title, brand=HOUSE, pid=None):
    """A product row of the store, under the id that the reader gives its title, or under another one."""
    pid = pid or kb_service.kb_product_id(brand, title)
    return {"id": pid, "brand": brand, "name": title}


def table(*rows):
    rows = [one if isinstance(one, dict) else row(one) for one in rows]
    return [row("Halden Rye Tidal Fern EDP 100ml", "Halden Rye"), *rows]


def store(*rows):
    known = fls.StoreTitles()
    known.read(table(*rows))
    return known


def numbers(line):
    """The words that a line of counts gives a number, but the zeros."""
    pairs = [part.split("=") for part in line.split(" ")]
    counts = {pair[0]: pair[1] for pair in pairs if len(pair) == 2}
    assert [word for word in counts if word in WORDS] == WORDS
    return {word: int(counts[word]) for word in WORDS if counts[word] != "0"}


def shop_list(*terms, name="Product type"):
    return text_rows._attribute(name, *terms)


def asked(terms, *rows, title=SILENT, brand=HOUSE, page="piece-1", more=(), **shelves):
    """The end of the id that a listing is filed under, and the word for why, in a shop that is filled. shelves: the
    names of its categories and tags."""
    lists, address = fls.Lists(store(*rows), {ONE}), "https://%s/product/%s/" % (
        ONE,
        page,
    )
    product = {"permalink": address, "attributes": [shop_list(*terms), *more]}
    product.update((kind, [{"name": n} for n in shelves[kind]]) for kind in shelves)
    pid = kb_service.kb_product_id(brand, title)
    assert pid.endswith("|-")
    filed = lists.file(ONE, brand, title, pid, product)
    [(why, count)] = numbers(lists.take(ONE)[0]).items()
    assert count == 1 and (filed == pid) == (why != "confirmed")
    if why == "confirmed":
        # it joins a row that stands, and the filing rule, which is asked next, leaves it there
        there = table(*rows)
        rule = KeyJoin(
            there, len({one["id"] for one in there}), split="apply", join="apply"
        )
        assert rule.place(filed, brand, title, address) == (filed, "stays")
    return filed.rpartition("|")[2], why


@pytest.mark.parametrize("strength", WRITTEN)
def test_a_silent_title_takes_the_strength_of_its_list_when_the_row_says_the_same(
    strength,
):
    said = "%s %s 50ml" % (NAME, WRITTEN[strength])
    assert asked([WRITTEN[strength]], said) == (strength, "confirmed")


@pytest.mark.parametrize("strength", WRITTEN)
def test_the_list_alone_fills_nothing(strength):
    assert asked([WRITTEN[strength]]) == ("-", "alone")
    # nor with the silent row that the listing itself made on an earlier night
    assert asked([WRITTEN[strength]], SILENT) == ("-", "alone")


PARIS = "Halden Paris"


@pytest.mark.parametrize(
    "title, brand, rows",
    [
        # a tester says it, and the bottle has no row with a strength: a list never makes one
        (SILENT, HOUSE, [NAME + " EDP 100ml Tester"]),
        # the row with the id is another perfume's: a house that shares the word Paris, a name with one letter more
        (
            "Halden Paris Ember Rose 100ml",
            PARIS,
            [
                row("Corvane Paris Ember Rose EDP 50ml", "Corvane Paris"),
                row("Halden Paris Ember Rose EDP 100ml Tester", PARIS),
            ],
        ),
        (
            "Maison Corvane Ember 100ml",
            HOUSE,
            ["Maison Corvane Ember X EDP 50ml", "Maison Corvane Ember EDP 9ml Tester"],
        ),
        # the same words in another order: the same id, and perhaps another perfume
        (SILENT, HOUSE, ["Maison Corvane Quill Ember EDP 50ml"]),
        # the id of the row names the strength, its title does not
        (
            SILENT,
            HOUSE,
            [row(NAME + " 50ml", pid=row(EDP)["id"]), NAME + " EDP 9ml Tester"],
        ),
    ],
)
def test_only_the_title_of_the_row_that_is_joined_confirms(title, brand, rows):
    assert asked(["EDP"], *rows, title=title, brand=brand) == ("-", "alone")


TWO_SIZES = [
    "100ml & 10ml",
    "100ml, 10ml",
    "100ml / 10ml",
    "100ml and 7.5ml",
    "100ml 10ml",
]


@pytest.mark.parametrize(
    "kind",
    [
        "Set",
        "Gift Set for Women",
        "(Gift Set)",
        "| Gift Set",
        "Natural Spray Vaporisateur for Women by Maison Corvane Gift Set",
        "G/S",
        "G S",
        "Refill",
        "Pack",
        *TWO_SIZES,
    ],
)
def test_a_bottle_never_joins_the_row_of_a_set(kind):
    # such a row stands under the bottle's own id
    said = row("%s EDP %s" % (NAME, kind))
    assert said["id"] == row(EDP)["id"]
    assert asked(["EDP"], said) == ("-", "alone")


@pytest.mark.parametrize("sizes", TWO_SIZES)
def test_two_sizes_in_one_title_are_a_gift_set(sizes):
    title = "%s %s" % (NAME, sizes)
    for said in (EDP, "%s EDP %s" % (NAME, sizes)):
        assert asked(["EDP"], said, title=title) == ("-", "other_kind")


@pytest.mark.parametrize(
    "other",
    [
        NAME + " EDT 50ml",
        NAME + " (W) EDT 50ml",
        "Ember Quill by Maison Corvane Eau de Toilette 30ml",
        NAME + " EDT 100ml Tester",  # the same name for the key, under another id
        # another name for the key, under the same id
        "Maison Corvane Quill Ember EDT 50ml",
        "Corvane Ember Quill EDT 50ml",
        "New Maison Corvane Ember Quill EDT 50ml",
        NAME + " Eau Fraiche 50ml",
        row(NAME + " 50ml", pid=row(NAME + " EDT 50ml")["id"]),  # its id alone says so
        row(NAME + " EDT 50ml", pid=row(SILENT)["id"]),  # its title alone says so
    ],
)
def test_another_strength_anywhere_in_the_store_leaves_the_listing_silent(other):
    assert asked(["EDP"], other, EDP) == ("-", "other_strength")
    assert asked(["EDP"], other) == ("-", "other_strength")


@pytest.mark.parametrize("listed, other", itertools.permutations(WRITTEN, 2))
def test_every_strength_speaks_against_every_other(listed, other):
    rows = ("%s %s 50ml" % (NAME, WRITTEN[one]) for one in (listed, other))
    assert asked([WRITTEN[listed]], *rows) == ("-", "other_strength")


def test_a_title_that_the_key_cannot_read_speaks_by_its_id():
    said = row("%s EDT %s" % (NAME, ARABIC), pid=row(NAME + " EDT 50ml")["id"])
    assert asked(["EDP"], EDP, said) == ("-", "other_strength")


def test_other_houses_and_other_perfumes_do_not_speak():
    others = (
        row("Halden Rye Ember Quill EDT 100ml", "Halden Rye"),
        "Maison Corvane Sable Nocturne EDT 100ml",
    )
    assert asked(["EDT"], *others) == ("-", "alone")
    assert asked(["EDP"], EDP, *others) == ("EDP", "confirmed")


VERSIONS = (
    "intense intensely intenso extreme elixir absolu absolue absolute essence extract fraiche leau legere light sport"
    " concentre concentree nectar ultra tonic fresh night limited edition eau cologne"
).split()


@pytest.mark.parametrize(
    "name",
    ["%s %s" % (NAME, word.title()) for word in VERSIONS]
    + [NAME + word for word in ("Parfum", "Extrait")],  # glued, so the id is silent
)
def test_a_special_version_stays_silent(name):
    assert asked(["EDP"], name + " EDP 50ml", title=name + " 100ml") == (
        "-",
        "version_word",
    )


def test_a_version_word_is_found_wherever_and_however_it_is_written():
    for title in (
        "MAISON CORVANE EMBER QUILL %sLIXIR 100 ML" % chr(201),
        NAME + " &Eacute;lixir 100ml",
        NAME + " ElixirNatural Spray 100ml",
        NAME + " (Elixir) 100ml",
        NAME + " 100ml | Elixir",
    ):
        assert asked(["EDP"], title=title) == ("-", "version_word"), title


@pytest.mark.parametrize("word", ["Sportsman", "Nightfall", "Lightning", "Freshwater"])
def test_a_word_that_only_begins_like_one_is_no_version_word(word):
    said, title = ("Maison Corvane %s %s" % (word, end) for end in ("EDP 50ml", "90ml"))
    assert asked(["EDP"], said, title=title) == ("EDP", "confirmed")


#: the attribute's name in Arabic
CONCENTRATION = "".join(map(chr, (1575, 1604, 1578, 1585, 1603, 1610, 1586)))


@pytest.mark.parametrize(
    "terms, more",
    [
        (["Eau de Parfum Intense"], []),
        (["EDP Intense"], []),
        (["EDP", "Intense"], []),
        (["EDP"], [("Concentration", "EDP Intense")]),
        (["EDP"], [(CONCENTRATION, "EDP Intense")]),
        (["EDP"], [("Version", "Intense")]),
        (["EDP"], [("Line", "Elixir")]),
        (["EDP"], [("Product Name", NAME + " Intense")]),
    ],
)
def test_a_version_that_only_the_list_names_does_not_join_the_plain_perfume(
    terms, more
):
    more = [shop_list(term, name=name) for name, term in more]
    assert asked(terms, EDP, more=more) == ("-", "version_word")


@pytest.mark.parametrize(
    "name, terms",
    [
        ("Product type", ["Tester"]),
        ("Condition", ["Tester"]),
        ("Packaging", ["Refill"]),
        ("Size", ["100ml", "100ml Tester"]),
        ("Contents", ["Gift Set"]),
        ("Contents", ["2 pcs"]),
        ("Contents", ["100ml + 10ml"]),
        ("Form", ["Perfume Oils"]),
        ("Form", ["Deodorants"]),
        ("Size", ["Decants"]),
        ("Quality", ["Master Copy"]),
        ("Condition", ["Unboxed"]),
    ],
)
def test_other_goods_that_only_the_list_names_are_not_the_bottle(name, terms):
    more = [shop_list(*terms, name=name)]
    assert asked(["EDP"], EDP, more=more) == ("-", "other_kind")


@pytest.mark.parametrize(
    "kind",
    [
        "Set",
        "Gift Set",
        "Tester",
        "Refill",
        "Hair Mist",
        "Body Spray",
        "Deodorant",
        "Travel Spray",
        "Dehn al Oud",
        "10ml +",
        "3 pcs",
    ],
)
def test_what_is_not_the_bottle_itself_stays_silent(kind):
    title = "%s %s 100ml" % (NAME, kind)
    assert asked(["EDP"], EDP, title=title) == ("-", "other_kind")


@pytest.mark.parametrize(
    "page, why",
    [
        ("ember-quill-100ml", "confirmed"),
        ("ember-quill-edp-100ml", "confirmed"),
        ("ember-quill-clone-100ml", "other_kind"),
        ("inspired-by-ember-quill", "other_kind"),
        ("ember-quill-gift-set", "other_kind"),
        ("ember-quill-intense-100ml", "version_word"),
        ("ember-quill-intense100ml", "version_word"),
        ("ember-quill-labsolu-100ml", "version_word"),
        ("ember-quill-replica-100ml", "other_kind"),
        ("ember_quill_tester", "other_kind"),
        ("ember-quill-edt-100ml", "other_strength"),
        ("ember-quill-e-d-t-100ml", "other_strength"),
        ("ember-quill-for-men-100ml", "row_gender"),
        ("ember-quill-m-100ml", "row_gender"),
        ("maison-corvane-ember-quill-eau-de-parfum-100ml-for-men", "row_gender"),
        # behind the name stand a language, a question or a mark
        ("ember-quill-edt/en", "other_strength"),
        ("ember-quill-edt/?v=1", "other_strength"),
        ("ember-quill-tester/#top", "other_kind"),
        ("ember%2Dquill%2Dfor%2Dmen", "row_gender"),
    ],
)
def test_the_address_of_the_page_speaks_too(page, why):
    assert asked(["EDP"], EDP, page=page) == ("EDP" if why == "confirmed" else "-", why)


def test_a_title_whose_strength_only_the_key_reads_is_held_against_the_list():
    title = NAME + " E. D. T. 100ml"
    assert asked(["EDP"], EDP, title=title) == ("-", "other_strength")
    assert asked(["EDT"], NAME + " EDT 50ml", title=title) == ("EDT", "confirmed")


@pytest.mark.parametrize(
    "title, rows",
    [
        (WOMEN, [MEN, NAME + " (W) EDP 50ml"]),
        (MEN, [NAME + " (W) EDP 50ml"]),
        (SILENT, [MEN, NAME + " (W) EDP 50ml"]),
        # the key gives a tester the bottle's name, and an id of its own
        (SILENT, [NAME + " (M) EDP 50ml", NAME + " (W) EDP 30ml Tester"]),
        # the same words in another order: another name, the same id
        (MEN, [NAME + " (M) EDP 50ml", "Maison Corvane Quill Ember (W) 30ml"]),
        (MEN, [NAME + " (M) EDP 50ml", NAME + " Gift Set for Women"]),
        # a letter without brackets
        (SILENT, [NAME + " (M) EDP 50ml", NAME + " W 30ml"]),
    ],
)
def test_a_name_that_is_known_for_men_and_for_women_stays_silent(title, rows):
    # the two are different perfumes, and the store's id holds no gender
    assert asked(["EDP"], *rows, title=title) == ("-", "both_genders")


UNISEX = NAME + " for Men and Women (Unisex) %s"


@pytest.mark.parametrize("title", [MEN, WOMEN])
def test_a_listing_for_one_gender_joins_only_a_row_that_names_it(title):
    same = title.replace("100ml", "EDP 50ml")
    assert asked(["EDP"], same, title=title) == ("EDP", "confirmed")
    # with a row that names none, the men's and the women's bottle would end in one row
    for said in (EDP, UNISEX % "EDP 50ml"):
        assert asked(["EDP"], said, title=title) == ("-", "row_gender")


@pytest.mark.parametrize("title", [SILENT, UNISEX % "100ml"])
@pytest.mark.parametrize("said", ["", " (M)", " (W)", " Unisex"])
def test_a_listing_for_no_one_gender_joins_the_one_row_there_is(title, said):
    assert asked(["EDP"], "%s%s EDP 50ml" % (NAME, said), title=title) == (
        "EDP",
        "confirmed",
    )


@pytest.mark.parametrize(
    "terms, rest",
    [
        (["Eau de Parfum for Women"], {}),
        (["Eau de Parfum", "Women"], {}),
        (["EDP"], {"more": [shop_list("Women", name="Gender")]}),
        (["EDP"], {"more": [shop_list("W", name="Gender")]}),
        # behind many others
        (
            ["EDP"],
            {
                "more": [shop_list("Note", name="N%d" % n) for n in range(20)]
                + [shop_list("Women", name="Gender")]
            },
        ),
        (["EDP"], {"page": "ember-quill-for-women-100ml"}),
        (["EDP"], {"page": "ember-quill-w-100ml"}),
    ],
)
def test_a_gender_that_only_the_list_or_the_address_names_counts(terms, rest):
    assert asked(terms, NAME + " (W) EDP 50ml", **rest) == ("EDP", "confirmed")
    assert asked(terms, NAME + " (M) EDP 50ml", **rest) == ("-", "both_genders")
    assert asked(terms, EDP, **rest) == ("-", "row_gender")
    # and against the title's own
    for said in (NAME + " (W) EDP 50ml", NAME + " (M) EDP 50ml", EDP):
        assert asked(terms, said, title=MEN, **rest) == ("-", "both_genders")


@pytest.mark.parametrize("kind", ["categories", "tags"])
@pytest.mark.parametrize(
    "names, why",
    [
        (["Women"], "both_genders"),
        (["Perfumes", "Ladies Perfume"], "both_genders"),
        (["Woman&#8217;s Perfume"], "both_genders"),
        (["#ForHer"], "both_genders"),
        (["WomenPerfume"], "both_genders"),
        (["Women | " + ARABIC], "both_genders"),
        (["Eau de Toilette"], "other_strength"),
        (["EDP", "EDT"], "other_strength"),
        (["%s / Eau de Toilette" % ARABIC], "other_strength"),
        (["EDT &#1593;&#1591;&#1585;"], "other_strength"),
        (["Testers"], "other_kind"),
        (["Perfumes", "Gift Sets"], "other_kind"),
        (["Hair Mist"], "other_kind"),
        (["Decants"], "other_kind"),
        (["Perfume Oils"], "other_kind"),
        (["Refills"], "other_kind"),
        (["Kits"], "other_kind"),
        (["Bundles"], "other_kind"),
        (["Packs"], "other_kind"),
        (["Clones"], "other_kind"),
        (["Dupes"], "other_kind"),
        (["Alternatives", "Impressions"], "other_kind"),
        (["Imitation"], "other_kind"),
        # these say nothing against it
        (["Men"], "confirmed"),
        (["Men & Women"], "confirmed"),
        (["Men's Collection", "Gifts", "Parfums", ARABIC], "confirmed"),
        (["Eau de Parfum"], "confirmed"),
        (["Halden Rye", "New Arrivals", "Fresh", "Intense Scents"], "confirmed"),
    ],
)
def test_a_category_or_a_tag_speaks_against_a_fill(kind, names, why):
    end = "EDP" if why == "confirmed" else "-"
    assert asked(["EDP"], NAME + " (M) EDP 50ml", **{kind: names}) == (end, why)


@pytest.mark.parametrize("said", ["", " (M)", " (W)"])
def test_a_page_on_the_shelves_of_both_genders_is_for_all(said):
    said = "%s%s EDP 50ml" % (NAME, said)
    for shelves in (
        {"categories": ["Men", "Women"]},
        {"categories": ["Gifts for Him", "Women's Perfumes", "Unisex"]},
        {"categories": ["Men"], "tags": ["Women"]},
    ):
        assert asked(["EDP"], said, **shelves) == ("EDP", "confirmed")
        # what else they say still counts, and so does the list
        assert asked(["EDT"], said, **shelves) == ("-", "other_strength")
    assert asked(["EDP"], said, categories=["Men", "Women", "EDT"])[0] == "-"
    more = [shop_list("Men", name="Gender"), shop_list("Women", name="For")]
    assert asked(["EDP"], said, more=more) == ("-", "both_genders")


SPELLINGS = [
    (word, " (W)")
    for word in (
        "men mens man mans him his male males gent gents gentleman gentlemen homme hommes boy boys"
    ).split()
] + [
    (word, " (M)")
    for word in (
        "women womens woman womans her hers female females lady ladys ladies femme femmes girl girls"
    ).split()
]


@pytest.mark.parametrize("word, other", SPELLINGS)
def test_every_spelling_of_a_gender_is_heard_in_the_other_texts(word, other):
    said = "%s%s EDP 50ml" % (NAME, other)
    for rest in (
        {"tags": [word.title()]},
        {"more": [shop_list(word, name="Gender")]},
        {"page": "ember-quill-%s-100ml" % word},
    ):
        assert asked(["EDP"], said, **rest) == ("-", "both_genders"), rest


@pytest.mark.parametrize(
    "title, brand, page, own, other",
    [
        ("Maison Corvane Quill Girl", HOUSE, "quill-girl", "Women", "Men"),
        ("Maison Corvane L'Homme", HOUSE, "corvane-l-homme", "Men", "Women"),
        # the word is the house's
        ("Lady Halden Ember Quill", "Lady Halden", "lady-halden-quill", "Men", None),
        ("Ember Quill", "Lady Halden", "lady-halden-ember-quill", "Women", None),
    ],
)
def test_a_gender_word_of_a_name_asks_nothing_of_the_row(
    title, brand, page, own, other
):
    said = row(title + " EDP 50ml", brand)
    given = {"title": title + " 100ml", "brand": brand, "page": page}
    assert asked(["EDP"], said, **given) == ("EDP", "confirmed")
    assert asked(["EDP"], said, categories=[own], **given) == ("EDP", "confirmed")
    if other:
        # but a shelf for the other gender is a doubt
        assert asked(["EDP"], said, tags=[other], **given) == ("-", "both_genders")


@pytest.mark.parametrize("gender", ["Men", "Women"])
def test_the_gender_of_a_category_asks_nothing_of_the_row(gender):
    # a shop sorts each bottle under one, and most of the stored titles name none
    assert asked(["EDP"], EDP, categories=[gender]) == ("EDP", "confirmed")
    # the title's own does
    title = "%s for %s 100ml" % (NAME, gender)
    assert asked(["EDP"], EDP, title=title, categories=[gender]) == ("-", "row_gender")


def test_a_shelf_that_is_none_does_not_hide_the_next():
    said = NAME + " (M) EDP 50ml"
    for shelves in (
        {"categories": None, "tags": [{"name": "Women"}]},
        {"categories": [None, "Perfumes", {}, {"name": "Women"}]},
        # an answer may number them
        {"categories": {"1": {"name": "Perfumes"}, "4": {"name": "Women"}}},
    ):
        lists = fls.Lists(store(said), {ONE})
        product = {"attributes": [shop_list("EDP")], **shelves}
        pid = row(SILENT)["id"]
        assert lists.file(ONE, HOUSE, SILENT, pid, product) == pid
        assert numbers(lists.take(ONE)[0]) == {"both_genders": 1}


def test_the_titles_own_words_count_whatever_stands_in_the_list():
    # the text read takes these two words for an Eau de Parfum; the key reads nothing in them
    assert asked([ARABIC], EDP) == ("EDP", "confirmed")
    assert asked([ARABIC], EDP, title=MEN) == ("-", "row_gender")
    silent = NAME + " E. D. T. 100ml"
    assert asked([ARABIC], EDP, title=silent) == ("-", "other_strength")


@pytest.mark.parametrize("terms", [[], ["EDP", "EDT"], ["Body Mist"], ["EDP Elixir"]])
def test_a_list_without_one_plain_strength_fills_nothing(terms):
    assert asked(terms, EDP) == ("-", "list_none")


def test_a_list_too_long_to_look_through_fills_nothing():
    # one term is the strength
    long, longer = (
        [shop_list(*("Note %d" % n for n in range(count)), name="Notes")]
        for count in (59, 60)
    )
    assert asked(["EDP"], EDP, more=long) == ("EDP", "confirmed")
    assert asked(["EDP"], EDP, more=longer) == ("-", "list_none")
    # the categories and tags count with it
    assert asked(["EDP"], EDP, more=long, tags=["Rose"]) == ("-", "list_none")
    # a name that the key would not read to its end
    assert asked(["EDP"], EDP, tags=["Rose " * 95]) == ("EDP", "confirmed")
    assert asked(["EDP"], EDP, tags=["Rose " * 15] * 50) == ("EDP", "confirmed")
    assert asked(["EDP"], EDP, tags=["Rose " * 110]) == ("-", "list_none")


def test_other_things_of_a_list_do_not_speak():
    odd = [
        None,
        {"name": "Season"},
        {"name": "Season", "terms": None},
        {"name": "Season", "terms": [None, "Winter", {}, {"name": "Fresh Night"}]},
    ]
    assert asked(["EDP"], EDP, more=odd) == ("EDP", "confirmed")


def test_a_title_that_the_key_cannot_read_stays_silent():
    title = "%s %s 100ml" % (NAME, ARABIC)
    assert asked(["EDP"], EDP, title=title) == ("-", "no_name")


def test_a_title_too_long_to_read_stays_silent():
    long = "%s 100ml %s" % (NAME, "x " * 1000)
    assert asked(["EDP"], EDP, title=long) == ("-", "no_name")
    # nor does a stored one stand in the way
    assert asked(["EDP"], EDP, row(long, pid=row(SILENT)["id"])) == ("EDP", "confirmed")


def test_goods_of_another_category_only_count():
    other = {"id": "skincare|b", "brand": HOUSE, "name": NAME + " EDT 50ml"}
    assert store(EDP, other).rows == 3
    assert asked(["EDP"], EDP, other) == ("EDP", "confirmed")


@pytest.mark.parametrize(
    "broken",
    [None, "row", {}, {"id": "a|b|-", "brand": HOUSE}, dict(row(EDP), name=None)],
)
def test_a_row_that_cannot_be_read_is_a_fault_of_the_whole_read(broken):
    with pytest.raises((AttributeError, KeyError, TypeError)):
        store(EDP).read([broken])


def test_the_answers_do_not_hang_on_the_order_of_the_listings():
    """The store as it stood at the start decides alone: a listing of tonight is heard from tomorrow on, when it stands
    in the store."""
    product = {"attributes": [shop_list("EDP")]}
    feed = [MEN, WOMEN, SILENT, NAME + " EDT 30ml", NAME + " (W) EDP 30ml"]
    seen = set()
    for order in itertools.permutations(feed):
        lists = fls.Lists(store(NAME + " (M) EDP 50ml"), {ONE})
        filed = {t: lists.file(ONE, HOUSE, t, row(t)["id"], product) for t in order}
        seen.add(tuple(filed[title].rpartition("|")[2] for title in feed))
    assert seen == {("EDP", "-", "EDP", "EDT", "EDP")}


def test_a_candidate_is_one_short_line_of_the_log():
    """With the start of its whole list and of its categories and tags, so that a check by hand sees what spoke."""
    title, terms = " Ember\n\tQuill " + "x" * 300, [
        ("Gender", "Men"),
        ("Notes", "y" * 400),
    ]
    shelves = [("category", "Men"), ("tag", "z" * 400)]
    assert fls.line("shop.example", title, "EDP", "alone", 1, terms, shelves) == (
        "list_strength host=shop.example list=EDP reason=alone stock=1 title=Ember Quill "
        + "x" * 108
        + " terms=Gender: Men; Notes: "
        + "y" * 280
        + " shelves=category: Men; tag: "
        + "z" * 180
    )
    short = fls.line("shop.example", "Ember Quill", "EDT", "version_word", None, [], [])
    assert short == (
        "list_strength host=shop.example list=EDT reason=version_word stock=0 title=Ember Quill terms=- shelves=-"
    )


# ---------------------------------------------------------------------------------------------------------- the walk

FLAG = "ENABLE_FEED_WALKER_LIST_STRENGTH"
MODULE = "scripts.feed_list_strength"
MAKER = text_rows.HOUSE  # Orvelle
_clean_env = text_rows._clean_env


def listing(n, name, *strengths, host=ONE, **more):
    attributes = [shop_list(*strengths)] if strengths else []
    return dict(
        text_rows._woo(n, name, attributes, **more),
        permalink="https://%s/product/piece-%d/" % (host, n),
    )


FIRST = [
    listing(1, "Orvelle Tide (M) 100ml", "EDP"),  # filled
    listing(2, "Orvelle Coral 75ml EDP", "EDT"),  # its title says it
    listing(3, "Orvelle Pine 50ml"),  # no list
    listing(4, "Orvelle Moss 100ml", "EDP"),  # the store knows it as an EDT
    listing(5, "Orvelle Fern 100ml", "Extrait de Parfum", is_in_stock=False),  # filled
    listing(6, "Orvelle Vale Intense 100ml", "EDP"),
    listing(9, "Orvelle Dune 100ml", "EDP"),  # the list alone says it
]
SECOND = [
    listing(7, "Orvelle Tide (W) 50ml", "EDP", host=TWO),  # the row is the men's
    listing(8, "Orvelle Reed 30ml", "EDT", host=TWO),  # filled
]
#: the category that each page of the fixture stands under
SHELF = " shelves=category: Perfume"
OTHER = row("Halden Rye Tidal Fern EDP 100ml", "Halden Rye")
STORE = [
    OTHER,
    row("Orvelle Moss EDT 50ml", MAKER),
    row("Orvelle Fern Extrait de Parfum 50ml", MAKER),
    row("Orvelle Tide (M) EDP 30ml", MAKER),
    row("Orvelle Reed EDT 90ml", MAKER),
]


class Query(d09.FakeQuery):
    def execute(self):
        answer = super().execute()
        if self.table == "kb_products" and self.kind() == "select":
            [(_, how)] = self.arg("select")
            # an estimate would let a store that is read in part pass
            answer.count = self.client.counted if how.get("count") == "exact" else None
            for bounds, _ in self.arg("range"):
                answer.data = self.client.products[bounds[0] : bounds[1] + 1]
        return answer


WHOLE = object()


def walk(
    monkeypatch,
    tmp_path,
    caplog,
    switch,
    products=STORE,
    fail=None,
    mode="apply",
    hosts=ONE + "," + TWO,
    text=None,
    first=FIRST,
    short=None,
    counted=WHOLE,
):
    """One run of the reader over two WooCommerce shops and a Shopify one, recorded whole. counted: the number of
    products that the table gives for itself."""
    common, reader = d09._mods()
    d09._set(monkeypatch, FLAG, switch)
    d09._set(monkeypatch, "FEED_WALKER_LIST_STRENGTH_HOSTS", hosts)
    d09._set(monkeypatch, text_rows.FLAG, text)
    d09._set(monkeypatch, "ENABLE_FEED_WALKER_PLAIN_NAMES", short)
    merchants = [
        d09._merchant(ONE, mechanism="woo_store_json", rank=1),
        d09._merchant(TWO, mechanism="woo_store_json", rank=2),
        d09._merchant(SHOPIFY, rank=3),
    ]
    piece = text_rows._shopify(1, "Orvelle Slate 100ml", "<p>Eau de Parfum</p>")
    probe = 200, {}, json.dumps({"product": {"variants": [{"price_currency": "BHD"}]}})
    routes = {
        "https://%s/wp-json" % ONE: d09._woo_page(first),
        "https://%s/wp-json" % TWO: d09._woo_page(SECOND),
        "https://%s/products.json" % SHOPIFY: d09._shop_page([piece]),
        "https://%s/products/" % SHOPIFY: probe,
    }
    rig = d09.Rig(monkeypatch, common, merchants=merchants, routes=routes, fail=fail)
    rig.client.products = list(products)
    rig.client.counted = len(products) if counted is WHOLE else counted
    rig.client.table = lambda name: Query(rig.client, name)
    paused = []

    async def pause(seconds):
        paused.append((seconds, len(caplog.records)))

    monkeypatch.setattr(reader.asyncio, "sleep", pause)
    path, start = tmp_path / "report.json", len(caplog.records)
    with caplog.at_level(logging.INFO):
        assert d09._run(reader, mode, monkeypatch, ["--report", str(path)]) == 0
    log = [
        (r.levelname, r.getMessage())
        for r in caplog.records[start:]
        if r.name in d09.G2_LOGGERS
    ]
    asked = [q for q in rig.client.executed if _reads_products(q)]
    # a row that stands in the store keeps its title: the row about the next nights rests on it
    puts = [
        q for q in rig.client.executed if q.table == "kb_products" and q.arg("upsert")
    ]
    assert all(q.arg("upsert")[0][1]["ignore_duplicates"] is True for q in puts)
    written = {
        t: rig.client.rows(t) for t in ("kb_products", "kb_variants", "kb_offers")
    }
    return {
        "own": [m.split(" ", 1)[1] for _, m in log if " list_strength" in m],
        "asked": len(asked),
        "paused": [
            (seconds, caplog.records[place].getMessage().split(" ", 1)[1])
            for seconds, place in paused
            if seconds
        ],
        "rest": [
            [(level, m) for level, m in log if " list_strength" not in m],
            [dict(f) for f in rig.fetches],
            list(rig.sleeps),
            written,
            d09._report(path),
        ],
    }


def _reads_products(query):
    return query.table == "kb_products" and query.kind() == "select"


def names(run):
    """The strength in the id of every product row that was written, by the name of the row."""
    products = run["rest"][3]["kb_products"]
    assert all(
        row["concentration"] == (row["id"].split("|")[-1].strip("-") or None)
        for row in products
    )
    return {row["name"]: row["concentration"] for row in products}


def test_off_never_asks_for_the_module_or_the_store(monkeypatch, tmp_path, caplog):
    monkeypatch.setitem(sys.modules, MODULE, None)  # an import would fail
    off = walk(monkeypatch, tmp_path, caplog, None)
    for word in ("", "0", "false", "off", "garbage"):
        assert walk(monkeypatch, tmp_path, caplog, word) == off, word
    assert off["own"] == [] and off["asked"] == 0
    assert names(off) == {
        "Orvelle Tide (M) 100ml": None,
        "Orvelle Coral 75ml EDP": "EDP",
        "Orvelle Pine 50ml": None,
        "Orvelle Moss 100ml": None,
        "Orvelle Fern 100ml": None,
        "Orvelle Vale Intense 100ml": None,
        "Orvelle Dune 100ml": None,
        "Orvelle Tide (W) 50ml": None,
        "Orvelle Reed 30ml": None,
        "Orvelle Slate 100ml": None,
    }


@pytest.mark.parametrize("mode", ["true", "apply"])
def test_dry_changes_nothing_and_says_what_would_be_filled(
    monkeypatch, tmp_path, caplog, mode
):
    off = walk(monkeypatch, tmp_path, caplog, None, mode=mode)
    dry = walk(monkeypatch, tmp_path, caplog, "1", mode=mode)
    assert dry["rest"] == off["rest"] and dry["asked"] == 2  # the count and one page
    head = "list_strength host=%s list=%s reason=%s stock=%d title=%s terms=Product type: %s"
    head += SHELF
    one, two, whole = (m for m in dry["own"] if not m.startswith("list_strength host="))
    assert [m for m in dry["own"] if m.startswith("list_strength host=")] == [
        head % (ONE, "EDP", "confirmed", 1, "Orvelle Tide (M) 100ml", "EDP"),
        head % (ONE, "EDP", "other_strength", 1, "Orvelle Moss 100ml", "EDP"),
        head
        % (ONE, "Extrait", "confirmed", 0, "Orvelle Fern 100ml", "Extrait de Parfum"),
        head % (ONE, "EDP", "version_word", 1, "Orvelle Vale Intense 100ml", "EDP"),
        head % (ONE, "EDP", "alone", 1, "Orvelle Dune 100ml", "EDP"),
        head % (TWO, "EDP", "both_genders", 1, "Orvelle Tide (W) 50ml", "EDP"),
        head % (TWO, "EDT", "confirmed", 1, "Orvelle Reed 30ml", "EDT"),
    ]
    assert dry["own"].index(two) == 6  # each shop's counts, then its listings
    assert one.startswith("list_strength_host host=%s logged=5 of=5 confirmed=2 " % ONE)
    assert two.startswith("list_strength_host host=%s logged=2 of=2 confirmed=1 " % TWO)
    assert whole.startswith("list_strength_total rows=5 shops=0 unread=0 logged=7 ")
    first = {"alone": 1, "list_none": 1, "version_word": 1, "other_strength": 1}
    assert numbers(one) == {"confirmed": 2, **first}
    assert numbers(two) == {"confirmed": 1, "both_genders": 1}
    assert numbers(whole) == {"confirmed": 3, "both_genders": 1, **first}


def test_apply_files_the_listing_under_the_strength_and_keeps_its_name(
    monkeypatch, tmp_path, caplog
):
    off, on = (walk(monkeypatch, tmp_path, caplog, word) for word in (None, "apply"))
    filled = {
        "Orvelle Tide (M) 100ml": "EDP",
        "Orvelle Fern 100ml": "Extrait",
        "Orvelle Reed 30ml": "EDT",
    }
    assert names(on) == dict(names(off), **filled)
    before, after = off["rest"][3], on["rest"][3]
    assert [len(after[t]) for t in after] == [len(before[t]) for t in before]
    ids = {row["id"]: row["name"] for row in after["kb_products"]}
    sizes = {
        row["id"]: (ids[row["product_id"]], row["concentration"])
        for row in after["kb_variants"]
    }
    assert all(strength == names(on)[name] for name, strength in sizes.values())
    prices = lambda rows: sorted(
        (row["canonical_url"], row["amount"], row["in_stock"])
        for row in rows["kb_offers"]
    )
    assert prices(after) == prices(before) and {
        row["variant_id"] for row in after["kb_offers"]
    } <= set(sizes)
    kinds = [
        "list_strength_host",
        "list_strength",
        "list_strength_host",
        "list_strength_total",
    ]
    assert [
        m.split(" ")[0] for m in on["own"]
    ] == kinds  # the counts, and what rests on its list alone
    assert (
        on["own"][1]
        == "list_strength host="
        + ONE
        + " list=EDP reason=alone stock=1 title=Orvelle Dune 100ml terms=Product type: EDP"
        + SHELF
    )


def test_the_next_nights_file_the_same_way(monkeypatch, tmp_path, caplog):
    """A filled listing goes to the row whose title confirms it, and that title stays: an insert that finds its id in
    the store changes nothing. So a list never makes a product row, on no night."""
    tester = row("Orvelle Sedge EDP 100ml Tester", MAKER)
    first = [*FIRST, listing(10, "Orvelle Sedge 100ml", "EDP")]
    stored = {one["id"]: one for one in (*STORE, tester)}
    nights, new = [], []
    for _ in range(3):
        rows = list(stored.values())
        on = walk(monkeypatch, tmp_path, caplog, "apply", products=rows, first=first)
        rows = on["rest"][3]["kb_products"]
        nights.append(names(on))
        new.append({one["name"]: one["id"] for one in rows if one["id"] not in stored})
        for one in rows:
            stored.setdefault(one["id"], one)
    met = {"Orvelle Tide (M) 100ml", "Orvelle Fern 100ml", "Orvelle Reed 30ml"}
    assert set(nights[0]) - set(new[0]) == met and new[1] == new[2] == {}
    assert (
        nights[0]["Orvelle Sedge 100ml"] is None
    )  # a tester's row is not the bottle's
    assert nights[0]["Orvelle Tide (M) 100ml"] == "EDP"
    assert nights[0]["Orvelle Tide (W) 50ml"] is None
    # the bottle for women has a row since the first night: from then on its name is in doubt, for both bottles
    later = dict(nights[0], **{"Orvelle Tide (M) 100ml": None})
    assert nights[1] == nights[2] == later


def test_apply_fills_only_the_shops_of_the_setting(monkeypatch, tmp_path, caplog):
    off = walk(monkeypatch, tmp_path, caplog, None)
    dry = walk(monkeypatch, tmp_path, caplog, "1")
    for hosts, shops in ((None, 0), ("", 0), (" , ", 0), ("list-nine.example.com", 1)):
        on = walk(monkeypatch, tmp_path, caplog, "apply", hosts=hosts)
        assert on["rest"] == off["rest"] and on["own"][:-1] == dry["own"][:-1], hosts
        assert (
            " rows=5 shops=%d unread=%d logged=7 " % (shops, shops) in on["own"][-1]
        ), hosts
    one = walk(monkeypatch, tmp_path, caplog, "apply", hosts=" List-One.example.com ,")
    assert names(one) == dict(
        names(off), **{"Orvelle Tide (M) 100ml": "EDP", "Orvelle Fern 100ml": "Extrait"}
    )
    kinds = ["list_strength_host", "list_strength"] * 2 + [
        "list_strength",
        "list_strength_total",
    ]
    assert [
        m.split(" ")[0] for m in one["own"]
    ] == kinds and " shops=1 unread=0 logged=3 " in one["own"][-1]


def test_the_category_of_the_page_is_heard_in_the_walk(monkeypatch, tmp_path, caplog):
    """The stored row is the men's, and only the shop's category says for whom these two are."""
    first = [
        listing(n, name, "EDP", categories=[{"name": "Perfumes"}, {"name": gender}])
        for n, name, gender in (
            (1, "Orvelle Tide 100ml", "Women"),
            (2, "Orvelle Tide 30ml", "Men"),
        )
    ]
    off, on = (
        walk(monkeypatch, tmp_path, caplog, word, first=first)
        for word in (None, "apply")
    )
    filled = {"Orvelle Tide 30ml": "EDP", "Orvelle Reed 30ml": "EDT"}
    assert names(on) == dict(names(off), **filled)
    assert numbers(on["own"][0]) == {"confirmed": 1, "both_genders": 1}


def test_the_text_read_still_counts_what_the_titles_say(monkeypatch, tmp_path, caplog):
    runs = [
        walk(monkeypatch, tmp_path, caplog, word, text="1")
        for word in (None, "1", "apply")
    ]
    alone, dry, both = ([m for _, m in run["rest"][0] if " text" in m] for run in runs)
    assert alone == dry == both and any(" fill_field=5 " in m for m in alone)


def test_a_short_name_keeps_the_id_of_its_own_rule(monkeypatch, tmp_path, caplog):
    """RDR-PLAIN gives these two an id. The list is not asked for them, and the text read is told what each one's own
    title says, whatever the listing before it said."""
    first = [
        listing(1, "Orvelle Tide 100ml", "EDP"),
        listing(2, "Orvelle Y EDT 100ml", "EDP"),
        listing(3, "Orvelle Si 100ml", "EDP"),
    ]
    told, woo = [], text_rows.ftr.HostTexts.woo
    listen = lambda self, product, title, held: told.append(held) or woo(
        self, product, title, held
    )
    monkeypatch.setattr(text_rows.ftr.HostTexts, "woo", listen)
    off, dry, on = (
        walk(monkeypatch, tmp_path, caplog, word, first=first, short="apply", text="1")
        for word in (None, "1", "apply")
    )
    # the last two are the second shop's
    assert told == [None, "EDT", None, None, None] * 3
    assert (
        names(off)["Orvelle Y EDT 100ml"] == "EDT"
        and names(off)["Orvelle Si 100ml"] is None
    )
    filled = {"Orvelle Tide 100ml": "EDP", "Orvelle Reed 30ml": "EDT"}
    assert names(on) == dict(names(off), **filled)
    assert dry["rest"] == off["rest"]
    assert numbers(on["own"][0]) == {"confirmed": 1}


def test_the_filing_rule_places_the_filled_listing(monkeypatch, tmp_path, caplog):
    """CK2b-P2-5 is asked with the filled id and leaves the listing where it is: the title of that row says the same."""
    tide, moss, fern, vale = (
        "fragrances|orvelle|%s" % name for name in ("tide", "moss", "fern", "vale")
    )
    stored = [
        filing._stored(tide + "|EDP", MAKER, "Orvelle Tide EDP 50ml"),
        # a gift set under the bottle's id: the bottle does not join it
        filing._stored(moss + "|EDP", MAKER, "Orvelle Moss EDP Gift Set for Women"),
        filing._stored(fern + "|EDT", MAKER, "Orvelle Fern (W) EDT 30ml"),
        # another one: that rule would give the bottle a new row, with the strength of the list
        filing._stored(vale + "|EDP", MAKER, "Orvelle Vale EDP 100ml & 10ml"),
    ]
    feed = [
        listing(1, "Orvelle Tide 100ml", "EDP"),
        listing(2, "Orvelle Moss 100ml", "EDP"),
        listing(3, "Orvelle Fern (W) 50ml", "EDT"),
        listing(4, "Orvelle Vale 100ml", "EDP"),
    ]
    d09._set(monkeypatch, "FEED_WALKER_LIST_STRENGTH_HOSTS", ONE)
    ids = {}
    for switch, rule in (
        (None, "apply"),
        ("apply", None),
        ("apply", "true"),
        ("apply", "apply"),
    ):
        d09._set(monkeypatch, FLAG, switch)
        kinds = {ONE: "woo_store_json"}
        rig = filing._run(
            monkeypatch,
            tmp_path,
            caplog,
            {ONE: feed},
            split=rule,
            join=rule,
            stored=stored,
            kinds=kinds,
        )
        ids[switch, rule] = [row["id"] for row in rig.client.rows("kb_products")]
        assert all(
            row["concentration"] == (row["id"].split("|")[-1].strip("-") or None)
            for row in rig.client.rows("kb_products")
        )
    today = [name + "|-" for name in (tide, moss, fern, vale)]
    assert ids.pop((None, "apply")) == today
    filled = [tide + "|EDP", today[1], fern + "|EDT", today[3]]
    assert list(ids.values()) == [filled] * 3


@pytest.mark.parametrize(
    "more, fault",
    [
        ({"fail": _reads_products}, "RuntimeError"),
        ({"products": []}, "ValueError"),
        ({"counted": len(STORE) + 1}, "ValueError"),  # a row is missing
        ({"products": [*STORE[1:], OTHER, OTHER], "counted": 6}, "ValueError"),
        ({"products": [*STORE, {"id": "a|b|EDP", "brand": "Halden Rye"}]}, "KeyError"),
        # a number that is none
        ({"counted": None}, "ValueError"),
        ({"counted": 0}, "ValueError"),
        ({"counted": True}, "ValueError"),
    ],
)
def test_a_store_that_is_not_read_whole_runs_the_walk_as_off(
    monkeypatch, tmp_path, caplog, more, fault
):
    off = walk(monkeypatch, tmp_path, caplog, None)
    on = walk(monkeypatch, tmp_path, caplog, "apply", **more)
    assert on["rest"] == off["rest"]
    assert on["own"] == ["list_strength_skipped (%s)" % fault]


def test_a_store_with_more_rows_than_pages_runs_the_walk_as_off(
    monkeypatch, tmp_path, caplog
):
    common, _ = d09._mods()
    monkeypatch.setattr(common, "PAGE_SIZE", 3)
    monkeypatch.setattr(common, "MAX_PAGES", 1)
    off = walk(monkeypatch, tmp_path, caplog, None)
    on = walk(monkeypatch, tmp_path, caplog, "apply")
    assert on["rest"] == off["rest"]
    assert on["own"] == ["list_strength_skipped (ValueError)"]


def test_a_read_that_fails_once_is_made_again_from_the_start(
    monkeypatch, tmp_path, caplog
):
    common, _ = d09._mods()
    monkeypatch.setattr(common, "PAGE_SIZE", 3)
    whole, reads = walk(monkeypatch, tmp_path, caplog, "apply"), []

    def fail(query):  # the count and the first page are given, the second page is lost
        reads.extend([query] * _reads_products(query))
        return _reads_products(query) and len(reads) == 3

    on = walk(monkeypatch, tmp_path, caplog, "apply", fail=fail)
    assert on["rest"] == whole["rest"] and on["own"] == whole["own"]
    assert (whole["asked"], on["asked"]) == (3, 6)


def test_the_store_is_read_to_its_last_page(monkeypatch, tmp_path, caplog):
    common, _ = d09._mods()
    monkeypatch.setattr(common, "PAGE_SIZE", 3)
    more = [row("Halden Rye Fern %d EDP 9ml" % n, "Halden Rye") for n in (7, 8)]
    last = row("Orvelle Tide EDT 30ml", MAKER)
    on = walk(monkeypatch, tmp_path, caplog, "apply", products=[*STORE, *more, last])
    # only the last row speaks against it
    assert on["asked"] == 4 and names(on)["Orvelle Tide (M) 100ml"] is None


def test_a_module_that_does_not_load_runs_the_walk_as_off(
    monkeypatch, tmp_path, caplog
):
    off = walk(monkeypatch, tmp_path, caplog, None)
    monkeypatch.setitem(sys.modules, MODULE, None)
    on = walk(monkeypatch, tmp_path, caplog, "apply")
    assert on["rest"] == off["rest"] and on["own"] == [
        "list_strength_skipped (ModuleNotFoundError)"
    ]


def test_a_fault_in_one_listing_is_counted_and_the_walk_goes_on(
    monkeypatch, tmp_path, caplog
):
    off, reason = walk(monkeypatch, tmp_path, caplog, None), fls.StoreTitles.reason

    def odd(self, pid, brand, title, *rest):
        if "Tide" in title:
            raise RuntimeError("odd")
        return reason(self, pid, brand, title, *rest)

    monkeypatch.setattr(fls.StoreTitles, "reason", odd)
    on = walk(monkeypatch, tmp_path, caplog, "apply")
    assert names(on) == dict(
        names(off), **{"Orvelle Fern 100ml": "Extrait", "Orvelle Reed 30ml": "EDT"}
    )
    counts = [m for m in on["own"] if "_host " in m or "_total " in m]
    assert [numbers(m)["error"] for m in counts] == [1, 1, 2]


def test_the_log_holds_no_more_lines_than_the_platform_takes(monkeypatch):
    monkeypatch.setattr(fls, "HOST_LINES", 3)
    monkeypatch.setattr(fls, "RUN_LINES", 5)
    lists = fls.Lists(store(), set())
    product, pid = {"attributes": [shop_list("EDP")]}, row(SILENT)["id"]
    for host, logged in ((ONE, 3), (TWO, 2), (SHOPIFY, 0)):
        for _ in range(4):
            assert lists.file(host, HOUSE, SILENT, pid, product) == pid
        said = lists.take(host)
        assert len(said) == 1 + logged and " logged=%d of=4 " % logged in said[0]
    assert lists.end().startswith(
        "list_strength_total rows=1 shops=0 unread=0 logged=5 confirmed=0 alone=12 "
    )


def test_a_pause_stands_before_the_listings_of_a_shop(monkeypatch, tmp_path, caplog):
    # the text read's lines of the shop stand right before them
    dry = walk(monkeypatch, tmp_path, caplog, "1", text="1")
    shops = [m for m in dry["own"] if m.startswith("list_strength_host ")]
    assert len(shops) == 2 and dry["paused"] == [(1, m) for m in shops]
    counts = walk(monkeypatch, tmp_path, caplog, "apply", first=FIRST[2:3])
    assert len(counts["own"]) == 3 and counts["paused"] == []


def test_a_host_and_the_other_lines_of_its_second_fit_in_the_log():
    # the counts, the listings, and up to 101 lines of the shops' own words right behind them
    assert 1 + fls.HOST_LINES + 101 <= 500 and fls.RUN_LINES <= 4000


def test_the_deploy_file_watches_the_module():
    watched = json.loads(
        (d09.ROOT / "railway.feedwalker.json").read_text(encoding="utf-8")
    )["build"]["watchPatterns"]
    # and what it reads a listing with: a change there must reach the reader
    mine = {
        "scripts/feed_list_strength.py",
        "scripts/feed_text_read.py",
        "app/services/kb_key_join.py",
        "app/services/kb_store_key.py",
        "app/services/kb_parse.py",
        "app/services/stored_price_fallback.py",
    }
    assert mine <= set(watched)
