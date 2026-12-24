"""The read-only sample sheet for the store's matching (scripts/kb_match_sample.py).

RED rows (mNN) fail while the script does not exist, on an AssertionError inside
their own body: the script is reached through ``_mod()`` (find_spec and an
assertion) or ``_source()``. CONTROL rows (kNN) hold before the script and after:
the relation constants, the pinned client's own request builder with its transport
replaced in memory, the deploy files' watch lists and the columns of the migrations.

The script is driven through ``main(argv, client=...)`` with a stand-in store held in
memory: it records every step, answers from invented tables and raises on every
write. Its order of text can be chosen; ``order`` and ``gt`` use the same one.

One autouse fixture loads the app before any row and replaces the maker of the real
client, so no row can reach a real store. Every product is invented, every host is
under example.test, no row opens a socket and nothing is written outside tmp_path.
"""

import ast
import csv
import fnmatch
import hashlib
import importlib
import importlib.util
import io
import json
import logging
import os
import re
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "scripts.kb_match_sample"
SCRIPT_REL = "scripts/kb_match_sample.py"
TEST_REL = "tests/test_match_sample.py"
FORMAT_LIST = ".github/black-clean-paths.txt"
PRODUCTS = "kb_products"
VARIANTS = "kb_variants"
LATEST = "kb_offers_latest"
REDIRECTS = "kb_product_redirects"
ALPHA = "alpha.example.test"
BETA = "beta.example.test"
TH = "Testhouse"
ARABIC = "\u0639\u0637\u0631"
SEEN = "2026-11-02T06:00:00+00:00"
STEPS = {"table", "select", "eq", "in_", "gt", "order", "limit", "execute"}
DROP = object()
MARKS = (
    "brand_right",
    "line_right",
    "wrong_kind",
    "size_right",
    "price_right",
    "stored_twice",
    "twice_other_id",
    "note",
)
COLUMNS = (
    "no",
    "product_id",
    "brand",
    "line",
    "name",
    "concentration",
    "audience",
    "identity_confidence",
    "size_id",
    "size_ml",
    "offer_id",
    "shop",
    "market",
    "price",
    "currency",
    "price_kind",
    "evidence_rung",
    "offer_size_ml",
    "in_stock",
    "last_seen",
    "link",
    "possible_twins",
) + MARKS
SECRETS = ("testhouse", "ember", "fragrances", "example.test", "offer-1")

# ----------------------------------------------------------------------------
# reaching the script
# ----------------------------------------------------------------------------


def _mod():
    """The script, imported inside the row: a missing one is an AssertionError."""
    spec = importlib.util.find_spec(SCRIPT)
    assert spec is not None, SCRIPT_REL + " is missing"
    return importlib.import_module(SCRIPT)


def _source():
    path = ROOT / SCRIPT_REL
    assert path.is_file(), SCRIPT_REL + " is missing"
    return path.read_text(encoding="utf-8")


class _Maker:
    """The maker of the real client, replaced: it counts its calls."""

    def __init__(self):
        self.calls = 0
        self.store = None
        self.noisy = False

    def __call__(self):
        self.calls += 1
        if self.noisy:
            try:
                raise RuntimeError("invented")
            except RuntimeError:
                logging.getLogger("invented").warning("invented", exc_info=True)
            warnings.warn("invented", stacklevel=1)
        return self.store


@pytest.fixture(autouse=True)
def maker(monkeypatch):
    """The app first, then a stand-in for the maker of the real client."""
    importlib.import_module("app.main")
    made = _Maker()
    common = importlib.import_module("scripts.kb_seed_common")
    monkeypatch.setattr(common, "_admin_client", made)
    return made


@pytest.fixture
def run(capsys):
    """Run the script's main: (exit code, standard output, standard error)."""

    def go(*argv, client=None):
        capsys.readouterr()
        code = _mod().main([str(word) for word in argv], client=client)
        got = capsys.readouterr()
        return code, got.out, got.err

    return go


# ----------------------------------------------------------------------------
# the stand-in store
# ----------------------------------------------------------------------------


class WriteRefused(RuntimeError):
    """A write reached the stand-in store."""


class _ApiError(Exception):
    def __init__(self, code):
        super().__init__("%s: Testhouse Ember Nine at %s" % (code, ALPHA))
        self.code = code


class _Answer:
    def __init__(self, data):
        self.data = data


def _by_code_point(text):
    return tuple(ord(char) for char in text)


def _reversed(text):
    return tuple(-ord(char) for char in text) + (1,)


class _Ask:
    """One request: every step is recorded, ``execute`` answers it."""

    def __init__(self, store, table):
        self.store = store
        self.table = table
        self.steps = []
        self._step("table", table)

    def _step(self, *step):
        self.steps.append(step)
        self.store.steps.add(step[0])
        return self

    def select(self, columns):
        return self._step("select", columns)

    def eq(self, column, value):
        return self._step("eq", column, value)

    def in_(self, column, values):
        return self._step("in_", column, tuple(values))

    def gt(self, column, value):
        return self._step("gt", column, value)

    def order(self, column):
        return self._step("order", column)

    def limit(self, size):
        return self._step("limit", size)

    def _refuse(self, kind):
        self.store.writes.append((kind, self.table))
        raise WriteRefused(kind)

    def insert(self, *args, **words):
        self._refuse("insert")

    def upsert(self, *args, **words):
        self._refuse("upsert")

    def update(self, *args, **words):
        self._refuse("update")

    def delete(self, *args, **words):
        self._refuse("delete")

    def one(self, kind):
        """The arguments of the one step of this kind, or None."""
        found = [step[1:] for step in self.steps if step[0] == kind]
        assert len(found) < 2, "a step stands twice in one request: " + kind
        return found[0] if found else None

    def execute(self):
        self._step("execute")
        store = self.store
        store.asks.append(self)
        if store.noisy:
            logging.getLogger("invented").warning("asked for %s", self.table)
        self.size = None
        if len(store.asks) > store.most:
            raise RuntimeError("too many requests")
        if self.table in store.fail:
            raise store.fail[self.table]
        (key,), (size,) = self.one("order"), self.one("limit")
        rows = list(store.tables[self.table])
        if self.one("eq"):
            column, value = self.one("eq")
            rows = [row for row in rows if row[column] == value]
        if self.one("in_"):
            column, batch = self.one("in_")
            rows = [row for row in rows if row[column] in batch]
            rows = [row for row in rows if row[column] not in store.gone]
        if self.one("gt") and not store.stuck:
            column, last = self.one("gt")
            floor = store.rank(last)
            rows = [row for row in rows if store.rank(row[column]) > floor]
        rows.sort(key=lambda row: store.rank(row[key]))
        columns = [name.strip() for name in self.one("select")[0].split(",")]
        page = rows[: min(size, store.cap)]
        page = [{name: row[name] for name in columns} for row in page]
        if store.bend is not None:
            page = store.bend(self.table, self.one("in_"), page)
        self.size = len(page)
        self.last = page[-1][key] if self.size and isinstance(page, list) else None
        return _Answer(page)


class _Store:
    """Invented tables behind the client's steps; every write raises."""

    def __init__(self, products, variants=(), offers=(), lost=(), **more):
        self.tables = {
            PRODUCTS: list(products),
            VARIANTS: list(variants),
            LATEST: list(offers),
            REDIRECTS: [{"from_product_id": pid} for pid in lost],
        }
        self.rank = more.get("rank", _by_code_point)
        self.cap = more.get("cap", 500)
        self.most = more.get("most", 5000)
        self.stuck = more.get("stuck", False)
        self.gone = more.get("gone", ())
        self.fail = more.get("fail", {})
        self.bend = more.get("bend")
        self.noisy = more.get("noisy", False)
        self.asks = []
        self.steps = set()
        self.writes = []

    def table(self, name):
        return _Ask(self, name)

    def rpc(self, *args, **words):
        self.writes.append(("rpc", args[0]))
        raise WriteRefused("rpc")

    @property
    def storage(self):
        self.writes.append(("storage", ""))
        raise WriteRefused("storage")


def _pid(slug, strength="EDP"):
    return "fragrances|testhouse|%s|%s" % (slug, strength)


def _product(pid, name="Ember Nine", brand=TH, **more):
    row = {"id": pid, "brand": brand, "line": None, "name": name}
    row.update(concentration=None, audience=None, identity_confidence="high")
    row.update(more)
    return row


def _size(vid, size_ml=50):
    return {"id": vid, "product_id": vid.rpartition("|")[0], "size_ml": size_ml}


def _offer(oid, vid, shop=ALPHA, **more):
    row = {
        "id": oid,
        "variant_id": vid,
        "merchant_id": shop,
        "market": "BH",
        "amount": 25.5,
        "observed_currency": "BHD",
        "size_ml": None,
        "list_vs_sale": "list",
        "evidence_rung": "operator",
        "in_stock": True,
        "last_seen": SEEN,
        "canonical_url": "https://%s/p/ember" % shop,
    }
    row.update(more)
    return row


def _small(**more):
    """A store of one product with one size and one offer."""
    vid = _pid("ember-nine") + "|50"
    products = [_product(_pid("ember-nine"))]
    return _Store(products, [_size(vid)], [_offer("offer-1", vid)], **more)


def _draw(out, *more, seed=7):
    return ("draw", "--seed", seed, "--out", out) + more


def _refusal(word):
    return 2, "", "match sample: %s\n" % word


def _stats(got):
    """The numbers of the one line that a good draw prints."""
    code, out, err = got
    assert (code, err) == (0, ""), got
    assert out.count("\n") == 1 and out.endswith("\n"), out
    head, _, rest = out.strip().partition(" draw ")
    assert head == "[MATCH_SAMPLE]", out
    return dict(pair.split("=") for pair in rest.split(" "))


def _written(path):
    """The product lines of a file that draw wrote."""
    lines = path.read_text(encoding="ascii").splitlines()
    return [json.loads(line) for line in lines[1:]]


def _fold(data):
    return data.replace(b"\r\n", b"\n")


# ----------------------------------------------------------------------------
# the private file and the sheet, in the rows' own words
# ----------------------------------------------------------------------------


def _f_offer(oid, **more):
    row = {
        "id": oid,
        "shop": ALPHA,
        "market": "BH",
        "currency": "BHD",
        "amount": "25.5",
        "price_kind": "list",
        "evidence_rung": "operator",
        "size_ml": None,
        "in_stock": True,
        "last_seen": "2026-11-02T06:00:00Z",
        "url": "https://alpha.example.test/p/ember",
    }
    row.update(more)
    return row


def _f_size(sid, *offers, size_ml=50):
    return {"id": sid, "size_ml": size_ml, "offers": list(offers)}


def _f_product(pid, *sizes, name="Ember Nine", twins=(), **more):
    row = {"id": pid, "brand": TH, "line": None, "name": name}
    row.update(concentration="EDP", audience=None, identity_confidence="high")
    row.update(twins=None if twins is None else list(twins), sizes=list(sizes))
    row.update(more)
    return row


def _f_head(drawn, **more):
    row = {"match_sample": 1, "material": "store", "seed": 7, "frame": drawn}
    row.update(asked=200, drawn=drawn, scope="all", redirects_note=None)
    row.update(more)
    return row


def _dump(objects):
    lines = [json.dumps(item, separators=(",", ":")) + "\n" for item in objects]
    return "".join(lines).encode("ascii")


def _private(*products, **head):
    return _dump([_f_head(len(products), **head)] + list(products))


def _sheet(run, folder, data, name="one"):
    """The bytes of the sheet that the script makes of a private file."""
    source, target = folder / (name + ".jsonl"), folder / (name + ".csv")
    source.write_bytes(data)
    code, out, err = run("sheet", "--in", source, "--out", target)
    assert (code, err) == (0, ""), (code, out, err)
    return target.read_bytes()


def _cells(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def _csv(rows):
    buffer = io.StringIO(newline="")
    csv.writer(buffer).writerows(rows)
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")


def _put(data, changes):
    """The sheet with some cells changed: (data row from 0, column, value)."""
    rows = _cells(data)
    for row, column, value in changes:
        rows[row + 2][COLUMNS.index(column)] = value
    return _csv(rows)


def _mark(data, table):
    """The sheet with marks, one text of seven words a row; a point is no mark."""
    changes = []
    for row, words in enumerate(table):
        for column, word in zip(MARKS, words.split()):
            if word != ".":
                changes.append((row, column, word))
    return _put(data, changes)


def _sum(run, folder, data, name="marked"):
    path = folder / (name + ".csv")
    path.write_bytes(data)
    return run("sum", "--in", path)


def _line(name, numbers, unit="products"):
    keys = "yes no cannot empty none rate low high range if_open_no if_open_yes"
    pairs = ["%s=%s" % pair for pair in zip(keys.split(), numbers.split(), strict=True)]
    return "[MATCH_SAMPLE] %s unit=%s %s" % (name, unit, " ".join(pairs))


def _summed(got):
    """The lines of a good sum, by their first word."""
    code, out, err = got
    assert (code, err) == (0, ""), got
    lines = out.splitlines()
    assert len(lines) == 18, out
    return {re.split("[ =]", line)[1]: line for line in lines}


def _digest(head, rows):
    """The digest of a sheet's drawn cells, by the rule the sheet states."""
    lines = []
    for row in rows:
        cells = [cell.lstrip("'") for cell in row[:22]]
        lines.append(json.dumps(cells, separators=(",", ":")))
    text = "\n".join([head] + sorted(lines))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


THREE_LINES = (
    r'{"match_sample":1,"material":"store","seed":7,"frame":3,"asked":200,'
    r'"drawn":3,"scope":"all","redirects_note":null}'
    "\n"
    r'{"id":"fragrances|testhouse|road-moons|-","brand":"Testhouse","line":null,'
    r'"name":"Road Moons","concentration":null,"audience":null,'
    r'"identity_confidence":"high","twins":[],"sizes":[]}'
    "\n"
    r'{"id":"fragrances|testhouse|ember-nine-spray|EDT","brand":"Testhouse",'
    r'"line":null,"name":"Ember Nine Spray","concentration":"EDT",'
    r'"audience":null,"identity_confidence":"medium",'
    r'"twins":[{"id":"fragrances|testhouse|ember-nine|EDP",'
    r'"name":"Ember Nine"}],"sizes":['
    r'{"id":"fragrances|testhouse|ember-nine-spray|EDT|100","size_ml":100,'
    r'"offers":[]}]}'
    "\n"
    r'{"id":"fragrances|testhouse|ember-nine|EDP","brand":"Testhouse",'
    r'"line":null,"name":"Ember Nine","concentration":"EDP","audience":"men",'
    r'"identity_confidence":"high",'
    r'"twins":[{"id":"fragrances|testhouse|ember-nine-spray|EDT",'
    r'"name":"Ember Nine Spray"}],"sizes":['
    r'{"id":"fragrances|testhouse|ember-nine|EDP|50","size_ml":50,"offers":['
    r'{"id":"offer-1","shop":"alpha.example.test","market":"BH",'
    r'"currency":"BHD","amount":"25.5","price_kind":"list",'
    r'"evidence_rung":"operator","size_ml":null,'
    r'"in_stock":true,"last_seen":"2026-11-02T06:00:00Z",'
    r'"url":"https://alpha.example.test/p/ember"},'
    r'{"id":"offer-2","shop":"beta.example.test","market":"SA",'
    r'"currency":"SAR","amount":"240","price_kind":"sale",'
    r'"evidence_rung":"page_evidence","size_ml":50,'
    r'"in_stock":false,"last_seen":"2026-11-01T21:30:00Z",'
    r'"url":"https://beta.example.test/p/ember"}]}]}'
    "\n"
)
THREE_STATS = (
    "[MATCH_SAMPLE] draw seed=7 asked=200 frame=3 losers=0 redirects_missing=0"
    " scope=all drawn=3 sizes=2 offers=2 products_no_size=1 products_no_offer=2"
    " products_with_hint=2\n"
)


def _three():
    """The store behind THREE_LINES, its rows in another order."""
    ember, spray = _pid("ember-nine"), _pid("ember-nine-spray", "EDT")
    products = [
        _product(ember, concentration="EDP", audience="men"),
        _product(_pid("road-moons", "-"), "Road Moons"),
        _product(spray, "Ember Nine Spray", concentration="EDT"),
    ]
    products[2]["identity_confidence"] = "medium"
    offers = [
        _offer("offer-1", ember + "|50"),
    ]
    offers += [
        _offer(
            "offer-2",
            ember + "|50",
            BETA,
            market="SA",
            amount=240,
            observed_currency="SAR",
            size_ml=50,
            list_vs_sale="sale",
            evidence_rung="page_evidence",
            in_stock=False,
            last_seen="2026-11-02T00:30:00+03:00",
        )
    ]
    sizes = [_size(spray + "|100", 100), _size(ember + "|50")]
    return _Store(products, sizes, offers[::-1])


def _example():
    """The private file of the worked example: five products, eight rows."""
    one, two, three = _pid("p-one"), _pid("p-two"), _pid("p-three")
    four, five = _pid("p-four"), _pid("p-five")
    return _private(
        _f_product(
            one,
            _f_size(one + "|50", _f_offer("offer-1"), _f_offer("offer-2")),
            _f_size(one + "|100", _f_offer("offer-3"), size_ml=100),
        ),
        _f_product(two, _f_size(two + "|50", _f_offer("offer-4"))),
        _f_product(three, _f_size(three + "|50")),
        _f_product(four),
        _f_product(
            five,
            _f_size(five + "|50", _f_offer("offer-5")),
            _f_size(five + "|100", _f_offer("offer-6"), size_ml=100),
            identity_confidence="medium",
        ),
    )


EXAMPLE_MARKS = (
    "y y . y y n .",
    "y y . y n . .",
    "y y . y y . .",
    "y n strength . . y P9",
    ". . . . . n .",
    ". . . . . n .",
    "n ? . y n ? .",
    ". . . . y . .",
)
EXAMPLE_SUM = (
    "[MATCH_SAMPLE] sum seed=7 frame=5 asked=200 drawn=5 rows=8 scope=all"
    " material=store redirects=read",
    _line("brand", "2 1 0 0 2 66.7 20.8 93.9 wilson 66.7 66.7"),
    _line("line", "1 1 1 0 2 - 33.3 66.7 open 33.3 66.7"),
    _line("size", "1 0 1 0 3 - 50.0 100.0 open 50.0 100.0"),
    _line("price", "0 1 1 0 3 - 0.0 50.0 open 0.0 50.0"),
    _line("brand_offers", "4 1 0 1 0 80.0 24.3 98.0 wilson 66.7 83.3", "offers"),
    _line("line_offers", "3 1 1 1 0 75.0 16.9 97.8 wilson 50.0 83.3", "offers"),
    _line("size_offers", "3 0 1 1 1 100.0 20.7 100.0 wilson 60.0 100.0", "offers"),
    _line("price_offers", "2 1 1 1 1 66.7 9.4 97.5 wilson 40.0 80.0", "offers"),
    _line(
        "brand_offers_high", "4 0 0 0 0 100.0 29.4 100.0 wilson 100.0 100.0", "offers"
    ),
    _line("line_offers_high", "3 1 0 0 0 75.0 16.9 97.8 wilson 75.0 75.0", "offers"),
    _line(
        "size_offers_high", "3 0 0 0 1 100.0 20.7 100.0 wilson 100.0 100.0", "offers"
    ),
    _line("price_offers_high", "2 1 0 0 1 66.7 9.4 97.5 wilson 66.7 66.7", "offers"),
    _line("twice", "1 3 1 0 0 - 20.0 40.0 open 20.0 40.0"),
    "[MATCH_SAMPLE] kinds strength=1 audience=0 pack=0 set=0 tester=0 copy=0 other=0"
    " not_given=0",
    "[MATCH_SAMPLE] size_without_ml=0",
    "[MATCH_SAMPLE] size_without_link=1",
    "[MATCH_SAMPLE] twice_without_id=0",
)
EXAMPLE_OUT = "\n".join(EXAMPLE_SUM) + "\n"


def _marked(run, folder):
    return _mark(_sheet(run, folder, _example()), EXAMPLE_MARKS)


# ----------------------------------------------------------------------------
# the walker of the script's syntax tree
# ----------------------------------------------------------------------------

STORE_CALLS = set("table select eq in_ gt order limit execute".split())
OTHER_CALLS = set(
    "resolve_client add_argument parse_args add_subparsers add_parser sha256 "
    "hexdigest encode decode dumps loads writer reader writerow StringIO getvalue "
    "read write append add get items values setdefault join split strip lstrip lower "
    "casefold startswith partition isdigit format category normalize quote "
    "sqrt is_finite fromisoformat astimezone strftime utcoffset resolve is_dir "
    "lexists disable catch_warnings simplefilter".split()
)
FILE_CALLS = set(
    "rename renames replace move unlink remove rmdir removedirs rmtree truncate "
    "ftruncate write_text write_bytes copy copy2 copyfile".split()
)
PLAIN = set(
    "int str len sorted set frozenset dict list tuple range any all sum max min "
    "isinstance enumerate zip repr format open print type super getattr SystemExit "
    "Path Decimal".split()
)
WORDS = set("insert upsert update delete rpc put patch post storage".split())
TOP_IMPORTS = set(
    "__future__ argparse csv datetime decimal hashlib io json logging math os "
    "pathlib sys typing unicodedata urllib.parse warnings".split()
)
HOUSE = {
    "common": "kb_seed_common",
    "baseline": "kb_baseline",
    "coverage": "cron_kb_coverage",
}
HOUSE_READS = {
    ("common", "resolve_client"),
    ("common", "KB_PRODUCTS_TABLE"),
    ("common", "KB_VARIANTS_TABLE"),
    ("baseline", "KB_PRODUCT_REDIRECTS_TABLE"),
    ("coverage", "KB_OFFERS_LATEST_VIEW"),
}
TAKES_FUNCTION = set(
    "key type cls parser_class object_hook object_pairs_hook parse_int parse_float "
    "parse_constant opener".split()
)
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
GOOD_SOURCE = """
from pathlib import Path


class _Stop(Exception):
    def __init__(self, word):
        self.word = word


def _house(client):
    from scripts import cron_kb_coverage as coverage
    from scripts import kb_baseline as baseline
    from scripts import kb_seed_common as common

    made = common.resolve_client(client, "x")
    names = (common.KB_PRODUCTS_TABLE, common.KB_VARIANTS_TABLE)
    return made, names, baseline.KB_PRODUCT_REDIRECTS_TABLE


def _rows(client, table):
    answer = client.table(table).select("id").order("id").limit(500).execute()
    return getattr(answer, "data", None)


def _draw(path, client=None):
    client, names, losers = _house(client)
    if client is None:
        raise _Stop("no_client")
    with open(Path(path), "xb") as handle:
        handle.write(repr(sorted(_rows(client, losers), key=len)).encode("ascii"))
"""
BAD_SOURCES = (
    ("call", "delete", "def _a(client):\n    client.table('t').delete()\n"),
    ("call", "rpc", "def _a(client):\n    client.rpc('f')\n"),
    ("getattr", "getattr", "def _a(made):\n    getattr(made, 'upsert')('t')\n"),
    ("call", "launch", "def _a(made):\n    made.launch()\n"),
    ("bound", "open", "def _a(open):\n    return open('x', 'rb')\n"),
    ("bound", "len", "len = _rows\n"),
    ("bound", "print", "from os import remove as print\n"),
    ("import", "json", "def _a():\n    import json\n"),
    ("function", "key", "def _a(client):\n    sorted([], key=client.table)\n"),
    ("file", "replace", "import os\n\n\ndef _a():\n    os.replace('x', 'y')\n"),
    ("open", "open", "def _a(x):\n    open(x, 'wb')\n"),
    ("client", "Assign", "def _a(client):\n    alias = client\n"),
    ("store", "select", "def _a(made):\n    made.table('t').select('id')\n"),
    (
        "house",
        "common",
        "def _house():\n    from scripts import kb_seed_common as common\n\n"
        "    return common.KB_SOMETHING\n",
    ),
    ("assigned", "path", "import os\n\n\ndef _a():\n    os.path = 1\n"),
    ("decorator", "_a", "@_rows\ndef _a():\n    pass\n"),
    ("type", "type", "def _a():\n    type('A', (), {})\n"),
    ("word", "upsert", "NAME = 'upsert'\n"),
)


def _bound(node):
    """Every name that this one node of a syntax tree binds."""
    if isinstance(node, ast.Name):
        return [] if isinstance(node.ctx, ast.Load) else [node.id]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [a.asname or a.name.split(".")[0] for a in node.names]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return list(node.names)
    if isinstance(node, ast.MatchMapping):
        return [node.rest] if node.rest else []
    if isinstance(node, DEFS + (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return [node.name] if node.name else []
    return []


def _call_problems(node, home, known):
    """What is wrong with one call: its name, its arguments, its place."""
    func, args, words = node.func, node.args, node.keywords
    if isinstance(func, ast.Name):
        name, listed = func.id, func.id in known
    elif isinstance(func, ast.Attribute):
        name, listed = func.attr, func.attr in STORE_CALLS | OTHER_CALLS
        if name in STORE_CALLS and home != "_rows":
            yield "store", name
    else:
        name, listed = type(func).__name__, False
    if not listed:
        yield "call", name
    second = args[1].value if len(args) > 1 and _is_constant(args[1]) else None
    if name == "getattr" and second not in ("data", "code", "__name__"):
        yield "getattr", name
    if name == "open" and (second not in ("rb", "xb") or len(args) != 2 or words):
        yield "open", name
    if name in FILE_CALLS:
        yield "file", name
    if name == "type" and (len(args) != 1 or words or _is_starred(args[0])):
        yield "type", name
    for word in words:
        value = word.value
        fits = isinstance(value, ast.Lambda)
        fits = fits or (isinstance(value, ast.Name) and value.id in known)
        if word.arg in TAKES_FUNCTION and not fits:
            yield "function", word.arg
    for value in args + [word.value for word in words]:
        if isinstance(value, ast.Attribute):
            if value.attr in STORE_CALLS | OTHER_CALLS | FILE_CALLS | WORDS:
                yield "function", value.attr


def _is_constant(node):
    return isinstance(node, ast.Constant)


def _is_starred(node):
    return isinstance(node, ast.Starred)


def _import_problems(node, home):
    """What is wrong with one import: a pinned list at the top, one in _house."""
    names = [(a.name, a.asname) for a in node.names]
    if home == "_house":
        house = isinstance(node, ast.ImportFrom) and node.module == "scripts"
        for name, given in names:
            if not house or node.level or HOUSE.get(given) != name:
                yield "import", name
        return
    for name, given in names:
        module = node.module if isinstance(node, ast.ImportFrom) else name
        level = getattr(node, "level", 0)
        if home or level or given or name == "*" or module not in TOP_IMPORTS:
            yield "import", name


def _client_is_fine(node, up, home, own):
    """The client is asked for a table, handed to a function of the file, tested
    against None, or assigned from _house."""
    above = up[node]
    if not isinstance(node.ctx, ast.Load):
        while isinstance(above, (ast.Tuple, ast.List)):
            above = up[above]
        made = above.value if isinstance(above, ast.Assign) else None
        func = made.func if isinstance(made, ast.Call) else None
        return isinstance(func, ast.Name) and func.id == "_house"
    if isinstance(above, ast.Attribute):
        call = up[above]
        asked = isinstance(call, ast.Call) and call.func is above
        return asked and above.attr == "table"
    if isinstance(above, ast.Compare):
        sides = above.comparators
        plain = all(isinstance(op, (ast.Is, ast.IsNot)) for op in above.ops)
        return plain and all(_is_constant(s) and s.value is None for s in sides)
    call = up[above] if isinstance(above, ast.keyword) else above
    if not isinstance(call, ast.Call) or call.func is node:
        return False
    if isinstance(call.func, ast.Name):
        return call.func.id in own
    resolver = getattr(call.func, "attr", None) == "resolve_client"
    return home == "_house" and resolver


def _problems(source):
    """Every break of the closed lists, the rebinding rules and the import rules
    in a source text, as (kind, name) pairs; an empty list for a clean one."""
    tree = ast.parse(source)
    nodes = list(ast.walk(tree))
    up = {child: node for node in nodes for child in ast.iter_child_nodes(node)}
    own = {node.name for node in tree.body if isinstance(node, DEFS)}
    known = PLAIN | own
    modules, seen, found = set(), set(), []
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules.update(_bound(node))
    for node in nodes:
        top = node
        while top is not tree and up[top] is not tree:
            top = up[top]
        inside = isinstance(top, DEFS) and top is not node
        home = top.name if inside else ""
        for name in _bound(node):
            if name in WORDS:
                found.append(("word", name))
            if name not in known:
                continue
            first = isinstance(node, DEFS) and up[node] is tree and name not in seen
            seen.add(name)
            pinned = isinstance(node, ast.ImportFrom) and up[node] is tree
            pinned = pinned and (node.module, name) in (
                ("pathlib", "Path"),
                ("decimal", "Decimal"),
            )
            pinned = pinned and all(a.asname is None for a in node.names)
            if not (pinned or (first and name not in PLAIN)):
                found.append(("bound", name))
        if isinstance(node, ast.Call):
            found.extend(_call_problems(node, home, known))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            found.extend(_import_problems(node, home))
        elif isinstance(node, DEFS) and node.decorator_list:
            found.append(("decorator", node.name))
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, str) and node.value in WORDS:
                found.append(("word", node.value))
        elif isinstance(node, ast.keyword) and node.arg in WORDS:
            found.append(("word", node.arg))
        elif isinstance(node, ast.Attribute):
            if node.attr in WORDS:
                found.append(("word", node.attr))
            if not isinstance(node.ctx, ast.Load):
                on_self = isinstance(node.value, ast.Name) and node.value.id == "self"
                if not on_self or node.attr in known | STORE_CALLS | OTHER_CALLS:
                    found.append(("assigned", node.attr))
        elif isinstance(node, ast.Subscript) and not isinstance(node.ctx, ast.Load):
            root = node
            while isinstance(root, (ast.Subscript, ast.Attribute)):
                root = root.value
            if isinstance(root, ast.Name) and root.id in modules:
                found.append(("assigned", root.id))
        elif isinstance(node, ast.Name):
            above = up[node]
            if node.id in WORDS:
                found.append(("word", node.id))
            if node.id == "client" and not _client_is_fine(node, up, home, own):
                found.append(("client", type(above).__name__))
            if node.id in HOUSE:
                read = (node.id, getattr(above, "attr", None))
                called = isinstance(up[above], ast.Call) and up[above].func is above
                fits = home == "_house" and read in HOUSE_READS
                if not fits or called != (read[1] == "resolve_client"):
                    found.append(("house", node.id))
            if node.id == "_house":
                if not isinstance(above, ast.Call) or "_house()" in seen:
                    found.append(("house", node.id))
                seen.add("_house()")
    return found


# ----------------------------------------------------------------------------
# RED: draw
# ----------------------------------------------------------------------------


def test_match_sample_m01_draw_writes_the_private_file(run, tmp_path):
    _mod()
    out = tmp_path / "one.jsonl"
    got = run(*_draw(out), client=_three())
    assert got == (0, THREE_STATS, "")
    assert _fold(out.read_bytes()) == THREE_LINES.encode("ascii")


def test_match_sample_m02_a_merged_away_product_is_not_drawn(run, tmp_path):
    _mod()
    out = tmp_path / "one.jsonl"
    names = ("ember-nine", "road-moons", "nine-moons")
    products = [_product(_pid(name)) for name in names]
    store = _Store(products, lost=[_pid("road-moons")])
    stats = _stats(run(*_draw(out), client=store))
    assert (stats["losers"], stats["frame"], stats["drawn"]) == ("1", "2", "2")
    ids = {product["id"] for product in _written(out)}
    assert ids == {_pid("ember-nine"), _pid("nine-moons")}


def test_match_sample_m03_only_a_missing_redirect_table_is_passed_over(run, tmp_path):
    _mod()
    for code in ("42P01", "PGRST205"):
        out = tmp_path / (code + ".jsonl")
        store = _small(fail={REDIRECTS: _ApiError(code)})
        stats = _stats(run(*_draw(out), client=store))
        assert (stats["redirects_missing"], stats["losers"]) == ("1", "0")
        assert len(_written(out)) == 1
    out = tmp_path / "none.jsonl"
    for table, code in ((REDIRECTS, "42501"), (PRODUCTS, "42P01")):
        store = _small(fail={table: _ApiError(code)})
        got = run(*_draw(out), client=store)
        assert got == _refusal("store_read_failed (_ApiError)")
        assert not out.exists()


def test_match_sample_m04_the_stores_order_does_not_matter(run, tmp_path):
    _mod()
    products, sizes, offers = [], [], []
    for number in range(1, 9):
        pid = _pid("item-%02d" % number)
        products.append(_product(pid, "Ember Nine Item"))
        for size_ml in (50, 100):
            vid = "%s|%d" % (pid, size_ml)
            sizes.append(_size(vid, size_ml))
            for shop in (BETA, ALPHA):
                oid = "offer-%d-%d-%s" % (number, size_ml, shop[0])
                offers.append(_offer(oid, vid, shop))
    files = []
    for name, rank in (("up", _by_code_point), ("down", _reversed)):
        out = tmp_path / (name + ".jsonl")
        store = _Store(products, sizes, offers, rank=rank)
        stats = _stats(run(*_draw(out, "--n", 3), client=store))
        assert (stats["drawn"], stats["sizes"], stats["offers"]) == ("3", "6", "12")
        files.append(_fold(out.read_bytes()))
    assert files[0] == files[1]


def test_match_sample_m05_the_seed_decides_the_draw(run, tmp_path):
    _mod()
    products = [_product(_pid("item-%02d" % n)) for n in range(1, 9)]
    for seed, want in ((7, ("01", "03", "02")), (8, ("04", "03", "07"))):
        out = tmp_path / ("%d.jsonl" % seed)
        got = run(*_draw(out, "--n", 3, seed=seed), client=_Store(products))
        assert _stats(got)["seed"] == str(seed)
        ids = [product["id"] for product in _written(out)]
        assert ids == [_pid("item-" + number) for number in want]


def test_match_sample_m06_the_size_of_the_draw(run, tmp_path):
    _mod()
    products = [_product(_pid("item-%03d" % n), "Road") for n in range(230)]
    out = tmp_path / "default.jsonl"
    stats = _stats(run(*_draw(out), client=_Store(products)))
    assert (stats["asked"], stats["frame"], stats["drawn"]) == ("200", "230", "200")
    assert len(_written(out)) == 200
    out = tmp_path / "all.jsonl"
    stats = _stats(run(*_draw(out, "--n", 500), client=_Store(products)))
    assert (stats["asked"], stats["frame"], stats["drawn"]) == ("500", "230", "230")
    assert len(_written(out)) == 230


def test_match_sample_m07_a_shop_narrows_the_frame_and_the_offers(run, tmp_path):
    _mod()
    both, other, lost = _pid("ember-nine"), _pid("road-moons"), _pid("lost-road")
    products = [_product(both), _product(other), _product(_pid("nine-moons"))]
    products.append(_product(lost))
    sizes = [_size(pid + "|50") for pid in (both, other, lost)]
    offers = [
        _offer("offer-1", both + "|50", BETA),
        _offer("offer-2", both + "|50", market="SA"),
        _offer("offer-3", both + "|50", observed_currency="USD"),
        _offer("offer-4", both + "|50"),
        _offer("offer-5", other + "|50", BETA),
        _offer("offer-6", lost + "|50"),
    ]
    out = tmp_path / "one.jsonl"
    store = _Store(products, sizes, offers, [lost])
    got = run(*_draw(out, "--shop", " Alpha.Example.Test "), client=store)
    stats = _stats(got)
    assert (stats["scope"], stats["frame"], stats["offers"]) == ("shop", "1", "3")
    (product,) = _written(out)
    assert product["id"] == both
    # By market, then currency; here the ids alone say the opposite.
    ids = [offer["id"] for offer in product["sizes"][0]["offers"]]
    assert ids == ["offer-4", "offer-3", "offer-2"]
    # The twins come from the whole list, without the merged-away one.
    twins = [twin["id"] for twin in product["twins"]]
    assert twins == [_pid("nine-moons"), other]
    # Without the option every shop's offers are there, by shop first.
    out = tmp_path / "all.jsonl"
    _stats(run(*_draw(out), client=store))
    (product,) = [one for one in _written(out) if one["id"] == both]
    ids = [offer["id"] for offer in product["sizes"][0]["offers"]]
    assert ids == ["offer-4", "offer-3", "offer-2", "offer-1"]
    out = tmp_path / "none.jsonl"
    got = run(*_draw(out, "--shop", "gamma.example.test"), client=store)
    assert got == _refusal("frame_empty")
    assert not out.exists()


def test_match_sample_m08_a_read_ends_on_an_empty_page(run, tmp_path):
    _mod()
    slugs = ["item-%02d" % n for n in range(1, 9)]
    products = [_product(_pid(slug)) for slug in slugs]
    sizes = [_size("%s|%d" % (_pid(s), ml), ml) for s in slugs for ml in (50, 100)]
    offers = [_offer("offer-" + size["id"], size["id"]) for size in sizes]
    lost = [_pid("item-%02d" % n) for n in range(1, 5)]
    out = tmp_path / "one.jsonl"
    store = _Store(products, sizes, offers, lost, cap=3)
    stats = _stats(run(*_draw(out), client=store))
    assert (stats["losers"], stats["drawn"]) == ("4", "4")
    assert (stats["sizes"], stats["offers"]) == ("8", "8")
    reads = {}
    for ask in store.asks:
        reads.setdefault((ask.table, ask.one("eq"), ask.one("in_")), []).append(ask)
    assert len(reads) == 5
    for asks in reads.values():
        assert [ask.size > 0 for ask in asks] == [True] * (len(asks) - 1) + [False]
        assert asks[0].one("gt") is None
        for before, after in zip(asks, asks[1:]):
            assert after.one("gt") == (before.one("order")[0], before.last)
        assert {ask.one("limit") for ask in asks} == {(500,)}


def _cost(text):
    plain = re.compile(rb"[A-Za-z0-9_.~-]")
    data = text.encode("utf-8")
    return sum(1 if plain.match(data[n : n + 1]) else 3 for n in range(len(data))) + 9


def test_match_sample_m09_id_lists_are_bounded_by_their_length(run, tmp_path):
    _mod()
    head = "fragrances|"
    ids = [_pid("item-%03d" % n) for n in range(245)]
    ids += [head + ARABIC[0] * 500 + chr(0x0641 + n) for n in range(10)]
    ids += [head + ARABIC[0] * 230 + chr(0x0641 + n) for n in range(4)]
    ids += [head + "\U0001f525" * 501]
    assert len(ids) == 260 and max(len(pid) for pid in ids) == 512
    sizes = [_size(pid + "|50") for pid in ids]
    offers = [_offer("offer-%03d" % n, size["id"]) for n, size in enumerate(sizes)]
    store = _Store([_product(pid, "Road") for pid in ids], sizes, offers)
    stats = _stats(run(*_draw(tmp_path / "one.jsonl", "--n", 2000), client=store))
    assert (stats["drawn"], stats["offers"]) == ("260", "260")
    asked = {}
    for ask in store.asks:
        if ask.one("in_") and not ask.one("gt"):
            column, batch = ask.one("in_")
            costs = [_cost(text) for text in batch]
            assert 1 <= len(batch) <= 100
            assert len(batch) == 1 or sum(costs) + max(costs) + 15 <= 5000
            asked.setdefault((ask.table, column), []).extend(batch)
    assert set(asked) == {
        (PRODUCTS, "id"),
        (VARIANTS, "product_id"),
        (LATEST, "variant_id"),
    }
    want = sorted(size["id"] for size in sizes)
    assert sorted(asked[(PRODUCTS, "id")]) == sorted(ids)
    assert sorted(asked[(VARIANTS, "product_id")]) == sorted(ids)
    assert sorted(asked[(LATEST, "variant_id")]) == want


def test_match_sample_m10_a_page_given_again_ends_the_run(run, tmp_path):
    _mod()
    out = tmp_path / "one.jsonl"
    store = _small(stuck=True, most=50)
    got = run(*_draw(out), client=store)
    assert got == _refusal("store_read_failed (key_order)")
    assert not out.exists()


def test_match_sample_m11_a_product_gone_since_the_draw(run, tmp_path):
    _mod()
    out = tmp_path / "one.jsonl"
    products = [_product(_pid("ember-nine")), _product(_pid("road-moons"))]
    store = _Store(products, gone=(_pid("road-moons"),))
    assert run(*_draw(out), client=store) == _refusal("store_moved")
    assert not out.exists()


def test_match_sample_m12_no_client(run, maker, tmp_path):
    _mod()
    out = tmp_path / "one.jsonl"
    assert run(*_draw(out)) == _refusal("no_client")
    assert maker.calls == 1
    assert not out.exists()


def test_match_sample_m13_the_script_holds_no_call_that_writes():
    source = _source()
    assert _problems(GOOD_SOURCE) == []
    for kind, name, extra in BAD_SOURCES:
        found = _problems(GOOD_SOURCE + "\n\n" + extra)
        assert (kind, name) in found, "the walker does not refuse: " + extra
    assert _problems(source) == []
    # Run as a module, the script ends with the exit code of main.
    entry = "if __name__ == '__main__':\n    raise SystemExit(main(sys.argv[1:]))"
    assert ast.unparse(ast.parse(source).body[-1]) == entry


def test_match_sample_m14_draw_only_reads(run, tmp_path):
    _mod()
    whole, shop = _three(), _three()
    _stats(run(*_draw(tmp_path / "one.jsonl"), client=whole))
    _stats(run(*_draw(tmp_path / "two.jsonl", "--shop", ALPHA), client=shop))
    assert whole.writes == [] and shop.writes == []
    assert whole.steps == STEPS - {"eq"}
    assert shop.steps == STEPS


def test_match_sample_m15_no_output_in_the_checkout(run, maker, monkeypatch, tmp_path):
    mod = _mod()
    assert mod.ROOT == ROOT
    base = tmp_path.resolve()
    (base / "house").mkdir()
    (base / "other").mkdir()
    monkeypatch.setattr(mod, "ROOT", base / "house")
    maker.store = _small()
    out = os.path.join(str(base), "other", "..", "house", "x.jsonl")
    assert run(*_draw(out)) == _refusal("out_in_checkout")
    assert maker.calls == 0
    assert list((base / "house").iterdir()) == []


def test_match_sample_m16_no_output_in_any_checkout(run, maker, tmp_path):
    _mod()
    folder = tmp_path / "tree" / "deep"
    folder.mkdir(parents=True)
    (tmp_path / "tree" / ".git").write_text("gitdir: elsewhere\n", encoding="ascii")
    maker.store = _small()
    assert run(*_draw(folder / "x.jsonl")) == _refusal("out_in_checkout")
    assert maker.calls == 0
    source = tmp_path / "one.jsonl"
    source.write_bytes(_example())
    got = run("sheet", "--in", source, "--out", folder / "x.csv")
    assert got == _refusal("out_in_checkout")
    assert list(folder.iterdir()) == []


def test_match_sample_m17_no_file_is_overwritten(run, maker, tmp_path):
    _mod()
    out = tmp_path / "one.jsonl"
    out.write_bytes(b"kept")
    maker.store = _small()
    assert run(*_draw(out)) == _refusal("out_exists")
    assert maker.calls == 0
    assert out.read_bytes() == b"kept"


def _bend(table, change):
    """Bend one table's pages: change(batch or None, page)."""

    def bend(name, batch, page):
        return change(batch, page) if name == table and page else page

    return bend


def test_match_sample_m18_the_outputs_name_nothing(run, monkeypatch, tmp_path):
    mod = _mod()

    def quiet(got):
        text = (got[1] + got[2]).lower()
        assert [word for word in SECRETS if word in text] == []
        assert str(tmp_path).lower() not in text
        return got

    out = tmp_path / "one.jsonl"
    assert quiet(run(*_draw(out), client=_three())) == (0, THREE_STATS, "")

    new = tmp_path / "new.jsonl"
    pid = _pid("ember-nine")
    long_id = "fragrances|" + "e" * 502
    long_size = dict(_size(pid + "|50"), id=pid + "|" + "5" * (517 - len(pid)))
    raised = RuntimeError("Testhouse Ember Nine at " + ALPHA)
    bent = {
        "not_list": lambda batch, page: {"rows": page},
        "page_size": lambda batch, page: page * 501,
        "row_shape": lambda batch, page: [dict(page[0], brand=5)],
        "key_order": lambda batch, page: page * 2,
        "not_asked": lambda batch, page: (
            [dict(page[0], id=_pid("other"))] if batch else page
        ),
    }
    cases = [
        ("bad_argument", _draw(new, "--wrong", "Testhouse"), _small()),
        ("out_folder_missing", _draw(tmp_path / "ember" / "x.jsonl"), _small()),
        ("out_exists", _draw(out), _small()),
        ("no_client", _draw(new), None),
        ("frame_empty", _draw(new, "--shop", "ember.example.test"), _small()),
        ("store_moved", _draw(new), _small(gone=(pid,))),
        ("id_over_bound", _draw(new), _Store([_product(long_id)])),
        ("id_over_bound", _draw(new), _Store([_product(pid)], [long_size])),
        ("interrupted", _draw(new), _small(fail={PRODUCTS: KeyboardInterrupt()})),
    ]
    for table in (REDIRECTS, PRODUCTS, VARIANTS, LATEST):
        store = _small(fail={table: raised})
        cases.append(("store_read_failed (RuntimeError)", _draw(new), store))
    for detail, change in bent.items():
        store = _small(bend=_bend(PRODUCTS, change))
        cases.append(("store_read_failed (%s)" % detail, _draw(new), store))
    naive = _bend(LATEST, lambda batch, page: [dict(page[0], last_seen=SEEN[:19])])
    cases.append(("store_read_failed (row_shape)", _draw(new), _small(bend=naive)))
    for word, argv, store in cases:
        assert quiet(run(*argv, client=store)) == _refusal(word)
        assert not new.exists(), word

    with monkeypatch.context() as patch:
        patch.setattr(mod, "ROOT", tmp_path.resolve())
        got = quiet(run(*_draw(new), client=_small()))
        assert got == _refusal("out_in_checkout")

    def fail(*args, **words):
        raise raised

    with monkeypatch.context() as patch:
        patch.setattr(mod, "_house", fail)
        got = quiet(run(*_draw(new), client=_small()))
        assert got == _refusal("internal_error (RuntimeError)")

    with monkeypatch.context() as patch:
        patch.setattr(mod, "open", _opener(None), raising=False)
        got = quiet(run(*_draw(new), client=_small()))
        assert got == _refusal("out_write_failed")
    assert not new.exists()


def test_match_sample_m19_only_draw_loads_the_house(run, monkeypatch, tmp_path):
    mod = _mod()
    tree = ast.parse(_source())
    top = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
    assert top, "no import at the top"
    assert [p for node in top for p in _import_problems(node, "")] == []
    callers = []
    for part in tree.body:
        for node in ast.walk(part):
            if isinstance(node, ast.Name) and node.id == "_house":
                callers.append(getattr(part, "name", ""))
    assert len(callers) == 1 and callers[0], callers

    def fail(*args, **words):
        raise AssertionError("the house was asked for")

    monkeypatch.setattr(mod, "_house", fail)
    got = _sum(run, tmp_path, _marked(run, tmp_path))
    assert got == (0, EXAMPLE_OUT, "")
    got = run(*_draw(tmp_path / "x.jsonl"), client=_small())
    assert got == _refusal("internal_error (AssertionError)")


# ----------------------------------------------------------------------------
# RED: sheet
# ----------------------------------------------------------------------------


def test_match_sample_m20_the_whole_sheet(run, tmp_path):
    _mod()
    source, target = tmp_path / "one.jsonl", tmp_path / "one.csv"
    source.write_bytes(THREE_LINES.encode("ascii"))
    got = run("sheet", "--in", source, "--out", target)
    assert got == (0, "[MATCH_SAMPLE] sheet products=3 rows=4\n", "")
    ember = "fragrances|testhouse|ember-nine|EDP"
    spray = "fragrances|testhouse|ember-nine-spray|EDT"
    start = "3,%s,Testhouse,,Ember Nine,EDP,men,high,'%s|50,50," % (ember, ember)
    end = ",%s = Ember Nine Spray" % spray + "," * 8
    rows = [
        "1,fragrances|testhouse|road-moons|-,Testhouse,,Road Moons,,,high" + "," * 22,
        "2,%s,Testhouse,,Ember Nine Spray,EDT,,medium,'%s|100,100" % (spray, spray)
        + "," * 12
        + "%s = Ember Nine" % ember
        + "," * 8,
        start
        + "'offer-1,alpha.example.test,BH,25.5,BHD,list,operator,,yes,"
        + "utc 2026-11-02 06:00,https://alpha.example.test/p/ember"
        + end,
        start
        + "'offer-2,beta.example.test,SA,240,SAR,sale,page_evidence,50,no,"
        + "utc 2026-11-01 21:30,https://beta.example.test/p/ember"
        + end,
    ]
    head = "match-sample-sheet-1 seed=7 frame=3 asked=200 drawn=3 rows=4"
    head += " scope=all material=store redirects=read"
    digest = _digest(head, [row.split(",") for row in rows])
    lines = ["#%s digest=%s" % (head, digest), ",".join(COLUMNS)] + rows
    want = b"\xef\xbb\xbf" + "".join(line + "\n" for line in lines).encode("ascii")
    assert _fold(target.read_bytes()) == want


def test_match_sample_m21_one_apostrophe_before_a_risky_cell(run, tmp_path):
    _mod()
    risky = {
        "=Ember": "'=Ember",
        "+Ember": "'+Ember",
        "-Ember": "'-Ember",
        "@Ember": "'@Ember",
        "\t=Ember": "' =Ember",
        "=Ember 9": "'=Ember 9",
        "Ember 9": "'Ember 9",
        "Ember \u0669": "'Ember \u0669",
        "True": "'True",
        "False": "'False",
        "Ember": "Ember",
    }
    products = []
    for number, name in enumerate(risky):
        products.append(_f_product(_pid("item-" + "abcdefghijk"[number]), name=name))
    rows = _cells(_sheet(run, tmp_path, _private(*products)))[2:]
    assert [row[4] for row in rows] == list(risky.values())
    head = {"material": "other", "seed": None, "frame": None, "asked": None}
    data = _private(_f_product("007", twins=None), **head)
    assert _cells(_sheet(run, tmp_path, data, "two"))[2][1] == "'007"


def test_match_sample_m22_a_title_stays_on_one_row(run, tmp_path):
    _mod()
    product = _f_product(_pid("ember-nine"), name="Ember\r\nNine\tRoad")
    data = _sheet(run, tmp_path, _private(product))
    assert _fold(data).count(b"\n") == 3
    assert _cells(data)[2][4] == "Ember  Nine Road"


def test_match_sample_m23_a_broken_private_file(run, tmp_path):
    _mod()
    one, two = _pid("ember-nine"), _pid("road-moons")
    twin = {"id": two, "name": "Road Moons"}
    first = _f_product(one, _f_size(one + "|50", _f_offer("offer-1")), twins=[twin])
    second = _f_product(two, _f_size(two + "|50", _f_offer("offer-2")))
    six = [{"id": _pid("t-" + char), "name": "Road"} for char in "abcdef"]
    size, offer = (1, "sizes", 0), (1, "sizes", 0, "offers", 0)
    changes = [
        ((0, "match_sample"), 2),
        ((0, "match_sample"), True),
        ((0, "material"), "shop"),
        ((0, "seed"), -1),
        ((0, "seed"), True),
        ((0, "seed"), None),
        ((0, "frame"), 0),
        ((0, "frame"), 1),
        ((0, "asked"), 1),
        ((0, "scope"), "some"),
        ((0, "scope"), DROP),
        ((0, "extra"), 1),
        ((1, "extra"), 1),
        ((1, "line"), DROP),
        ((1, "brand"), None),
        ((1, "name"), ""),
        ((1, "name"), "E" * 601),
        ((1, "twins"), None),
        ((1, "twins"), six),
        ((1, "twins"), [twin, twin]),
        ((1, "twins"), [{"id": one, "name": "Ember Nine"}]),
        ((1, "twins"), [{"id": two}]),
        ((1, "sizes"), None),
        (size + ("size_ml",), 0),
        (size + ("size_ml",), 10000),
        (size + ("size_ml",), "50"),
        (size + ("size_ml",), True),
        (size + ("offers",), DROP),
        (offer + ("market",), None),
        (offer + ("amount",), 25.5),
        (offer + ("amount",), "0"),
        (offer + ("amount",), "-1"),
        (offer + ("amount",), "1e3"),
        (offer + ("amount",), "1.2.3"),
        (offer + ("amount",), "1" * 21),
        (offer + ("price_kind",), "new"),
        (offer + ("size_ml",), 0),
        (offer + ("in_stock",), "yes"),
        (offer + ("last_seen",), "2026-11-02T06:00:00"),
        (offer + ("last_seen",), "soon"),
        (offer + ("url",), "ftp://alpha.example.test/p"),
        ((2, "id"), one),
        ((2, "sizes", 0, "id"), one + "|50"),
        ((2, "sizes", 0, "offers", 0, "id"), "offer-1"),
    ]
    whole = _private(first, second)
    broken = []
    for path, value in changes:
        objects = [json.loads(line) for line in whole.splitlines()]
        place = objects
        for step in path[:-1]:
            place = place[step]
        if value is DROP:
            del place[path[-1]]
        else:
            place[path[-1]] = value
        broken.append((path[0] + 1, _dump(objects)))
    head, line, last = whole.splitlines(keepends=True)
    for text in (b"\n", b"not json\n", b"[]\n"):
        broken.append((2, head + text + line + last))
    # No product at all; other material with one null only; a key given twice.
    broken.append((1, head.replace(b'"drawn":2', b'"drawn":0')))
    broken.append((1, _private(first, second, material="other", seed=None)))
    broken.append((1, head.replace(b'"seed":7', b'"seed":7,"seed":7') + line + last))
    source, target = tmp_path / "one.jsonl", tmp_path / "one.csv"
    for number, data in broken:
        source.write_bytes(data)
        got = run("sheet", "--in", source, "--out", target)
        assert got == _refusal("file_shape (line %d)" % number), data[:2000]
        assert not target.exists()
    # Too few or too many products: the head and the count differ; any line is named.
    for data in (head + line, head.replace(b'"drawn":2', b'"drawn":1') + line + last):
        source.write_bytes(data)
        code, out, err = run("sheet", "--in", source, "--out", target)
        assert (code, out) == (2, "")
        assert re.fullmatch(r"match sample: file_shape \(line [1-9]\d*\)\n", err), err
        assert not target.exists()
    got = run("sheet", "--in", tmp_path / "missing.jsonl", "--out", target)
    assert got == _refusal("file_unreadable")
    assert not target.exists()
    source.write_bytes(whole)
    assert run("sheet", "--in", source, "--out", target)[0] == 0


def test_match_sample_m24_other_material(run, tmp_path):
    _mod()
    head = {"material": "other", "seed": None, "frame": None, "asked": None}
    data = _sheet(
        run, tmp_path, _private(_f_product(_pid("ember-nine"), twins=None), **head)
    )
    rows = _cells(data)
    want = "seed=- frame=- asked=- drawn=1 rows=1 scope=all material=other"
    want += " redirects=-"
    assert rows[0][0].startswith("#match-sample-sheet-1 %s digest=" % want)
    assert rows[2][21] == "not computed"
    lines = _summed(_sum(run, tmp_path, data))
    assert lines["sum"] == "[MATCH_SAMPLE] sum " + want


def test_match_sample_m25_the_frozen_digest(run, tmp_path):
    _mod()
    pid = _pid("ember-nine")
    offer = _f_offer("offer-1", size_ml=50, url="https://%s/p/ember-nine" % ALPHA)
    twin = {"id": _pid("ember-nine-spray"), "name": "Ember Nine Spray"}
    size = _f_size(pid + "|50", offer)
    product = _f_product(pid, size, name="9 Ember Nine", twins=[twin])
    rows = _cells(_sheet(run, tmp_path, _private(product)))
    assert rows[2][4] == "'9 Ember Nine"
    digest = "6457b5e292b49b36ea9b6adbea01be7fc5d68dd7a35063004ce4a462245c4fd5"
    assert rows[0][0].partition(" digest=")[2] == digest


# ----------------------------------------------------------------------------
# RED: sum
# ----------------------------------------------------------------------------


def test_match_sample_m26_the_worked_example(run, tmp_path):
    _mod()
    assert _sum(run, tmp_path, _marked(run, tmp_path)) == (0, EXAMPLE_OUT, "")


def test_match_sample_m27_a_changed_sheet(run, tmp_path):
    _mod()
    data = _marked(run, tmp_path)
    rows = _cells(data)
    seed = [rows[0][0].replace("seed=7", "seed=8")] + rows[0][1:]
    changed = (
        _put(data, [(0, "name", "Ember Nina")]),
        _csv(rows[:-1]),
        _csv(rows + rows[-1:]),
        _csv([seed] + rows[1:]),
    )
    for one in changed:
        assert one != data
        assert _sum(run, tmp_path, one) == _refusal("sheet_changed")


def test_match_sample_m28_a_sorted_and_padded_sheet(run, tmp_path):
    _mod()
    rows = _cells(_marked(run, tmp_path))
    empty = [""] * (len(COLUMNS) + 3)
    body = [row + [""] * 3 for row in reversed(rows[2:])]
    body = body[:4] + [empty] + body[4:] + [empty, empty]
    data = _csv([row + [""] * 3 for row in rows[:2]] + body)
    assert _sum(run, tmp_path, data) == (0, EXAMPLE_OUT, "")


def test_match_sample_m29_the_marks_that_are_read(run, tmp_path):
    _mod()
    sheet = _sheet(run, tmp_path, _example())
    marks = [(0, "brand_right", " Y "), (3, "brand_right", "N")]
    lines = _summed(_sum(run, tmp_path, _put(sheet, marks)))
    assert " yes=1 no=1 cannot=0 empty=4 " in lines["brand_offers"]
    for word in ("yes", "1", "x"):
        got = _sum(run, tmp_path, _put(sheet, [(1, "line_right", word)]))
        assert got == _refusal("mark_unknown (cells 1 first row 4)")
    marks = [(5, "brand_right", "yes"), (2, "price_right", "1")]
    got = _sum(run, tmp_path, _put(sheet, marks + [(2, "stored_twice", "x")]))
    assert got == _refusal("mark_unknown (cells 3 first row 5)")


def test_match_sample_m30_a_mark_with_nothing_to_judge(run, tmp_path):
    _mod()
    sheet = _sheet(run, tmp_path, _example())
    for row, column in ((4, "price_right"), (5, "size_right"), (5, "price_right")):
        got = _sum(run, tmp_path, _put(sheet, [(row, column, "y")]))
        want = "mark_without_subject (cells 1 first row %d)" % (row + 3)
        assert got == _refusal(want)


def test_match_sample_m31_a_sheet_nobody_marked(run, tmp_path):
    _mod()
    lines = _summed(_sum(run, tmp_path, _sheet(run, tmp_path, _example())))
    for name in ("brand", "line", "size", "price"):
        want = _line(name, "0 0 0 3 2 - 0.0 100.0 open 0.0 100.0")
        assert lines[name] == want
        want = _line(name + "_offers", "0 0 0 6 0 - - - - 0.0 100.0", "offers")
        assert lines[name + "_offers"] == want
    assert lines["twice"] == _line("twice", "0 0 0 5 0 - 0.0 100.0 open 0.0 100.0")
    data = _private(_f_product(_pid("ember-nine")), _f_product(_pid("road-moons")))
    lines = _summed(_sum(run, tmp_path, _sheet(run, tmp_path, data, "bare")))
    for name in ("brand", "line", "size", "price"):
        assert lines[name] == _line(name, "0 0 0 0 2 - - - - - -")
        for ending in ("_offers", "_offers_high"):
            want = _line(name + ending, "0 0 0 0 0 - - - - - -", "offers")
            assert lines[name + ending] == want


def test_match_sample_m32_a_twin_found_once_is_found(run, tmp_path):
    _mod()
    data = _sheet(run, tmp_path, _example())
    table = (". . . . . n .", ". . . . . y .", ". . . . . n P9", ". . . . . y P9")
    lines = _summed(_sum(run, tmp_path, _mark(data, table)))
    assert " yes=2 no=0 cannot=0 empty=3 " in lines["twice"]
    assert lines["twice_without_id"] == "[MATCH_SAMPLE] twice_without_id=1"


def test_match_sample_m33_the_interval(run, tmp_path):
    _mod()
    slugs = ["p-" + chr(97 + n // 26) + chr(97 + n % 26) for n in range(200)]
    products = []
    for slug in slugs:
        size = _f_size(_pid(slug) + "|50", _f_offer("offer-" + slug))
        products.append(_f_product(_pid(slug), size))
    data = _sheet(run, tmp_path, _private(*products))
    table = [("y" if n < 180 else "n") + " . . . . . ." for n in range(200)]
    lines = _summed(_sum(run, tmp_path, _mark(data, table)))
    assert " rate=90.0 low=85.1 high=93.4 " in lines["brand"]
    lines = _summed(_sum(run, tmp_path, _mark(data, ["y y . . . . ."] * 200)))
    assert " rate=100.0 low=98.1 high=100.0 " in lines["line"]
    data = _sheet(run, tmp_path, _private(*products[:100]), "two")
    table = ["y " + ("n" if n < 5 else ".") + " . . . . ." for n in range(100)]
    lines = _summed(_sum(run, tmp_path, _mark(data, table)))
    assert " rate=100.0 low=96.3 high=100.0 " in lines["brand"]
    assert " rate=0.0 low=0.0 high=43.4 " in lines["line_offers"]


def test_match_sample_m34_the_sum_names_nothing(run, tmp_path):
    _mod()
    note = "road note"
    data = _put(_marked(run, tmp_path), [(0, "note", note)])
    rows = _cells(data)
    past = [list(row) for row in rows]
    past[2].append(note)
    header = [rows[0], [note] + rows[1][1:]] + rows[2:]
    first = [[rows[0][0].replace("seed=7", "seed=x")]] + rows[1:]
    cases = (
        (data, (0, EXAMPLE_OUT, "")),
        (_put(data, [(0, "name", note)]), _refusal("sheet_changed")),
        (_csv(header), _refusal("sheet_header")),
        (_csv(first), _refusal("sheet_header")),
        (_csv(past), _refusal("sheet_shape (row 3)")),
        (b"\xff\xfe\xfa road note", _refusal("file_unreadable")),
        (
            _put(data, [(0, "brand_right", note)]),
            _refusal("mark_unknown (cells 1 first row 3)"),
        ),
    )
    for sheet, want in cases:
        got = _sum(run, tmp_path, sheet)
        assert got == want
        text = (got[1] + got[2]).lower()
        words = SECRETS + (note, "p9", str(tmp_path).lower())
        assert [word for word in words if word in text] == []
    got = run("sum", "--in", tmp_path / "missing.csv")
    assert got == _refusal("file_unreadable")


# ----------------------------------------------------------------------------
# RED: arguments, files, the hint, the silence
# ----------------------------------------------------------------------------


def test_match_sample_m35_bad_arguments(run, maker, tmp_path):
    _mod()
    out = str(tmp_path / "x.jsonl")
    maker.store = _small()
    seeds = ("-1", "2147483648", "+7", "1_0", "seven", "\u0667", "")
    cases = [
        (),
        ("launch",),
        ("--help",),
        ("draw", "--help"),
        ("draw", "-h"),
        ("draw", "--out", out),
        ("draw", "--seed", "7"),
        ("draw", "--se", "7", "--out", out),
        ("sheet",),
        ("sheet", "--out", out),
        ("sheet", "--in", out),
        ("sum",),
        ("sum", "--in", out, "--out", out),
        _draw(out, "--n", "0"),
        _draw(out, "--n", "2001"),
        _draw(out, "--n", "ten"),
        _draw(out, "--seed", "8"),
        _draw(out, "--seed=8"),
        _draw(out, "Testhouse"),
        _draw(out, "--shop", ""),
        _draw(out, "--shop", " "),
    ]
    cases += [_draw(out, seed=seed) for seed in seeds]
    for argv in cases:
        assert run(*argv) == _refusal("bad_argument"), argv
    assert maker.calls == 0
    assert list(tmp_path.iterdir()) == []


def test_match_sample_m36_plain_files_on_the_format_list():
    _source()
    listed = (ROOT / FORMAT_LIST).read_text(encoding="utf-8").splitlines()
    for rel in (SCRIPT_REL, TEST_REL):
        data = _fold((ROOT / rel).read_bytes())
        assert data.isascii(), rel
        assert b"\r" not in data, rel
        assert listed.count(rel) == 1, rel


def test_match_sample_m37_lost_apostrophes_do_not_matter(run, tmp_path):
    _mod()
    rows = _cells(_marked(run, tmp_path))
    bare = [[cell.removeprefix("'") for cell in row] for row in rows]
    assert bare != rows
    assert _sum(run, tmp_path, _csv(bare)) == (0, EXAMPLE_OUT, "")
    product = _f_product(_pid("ember-nine"), name="'9 Ember")
    data = _sheet(run, tmp_path, _private(product), "two")
    rows = _cells(data)
    assert rows[2][4] == "''9 Ember"
    bare = [[cell.removeprefix("'") for cell in row] for row in rows]
    assert bare != rows
    kept = _sum(run, tmp_path, data)
    assert kept[0] == 0
    assert _sum(run, tmp_path, _csv(bare)) == kept


def test_match_sample_m38_the_possible_twins(run, tmp_path):
    _mod()
    drawn = _pid("ember-nine-parfum")
    # Every road's rarest shared word is equally rare; the last one shares three words,
    # the others two.
    roads = (
        ("f", "Slate Road Eau de Parfum"),
        ("e", "Meadow Road de Parfum"),
        ("d", "Copper Road Eau de"),
        ("c", "Linen Road Eau Parfum"),
        ("b", "North Road de Parfum"),
        ("a", "Cedar Road Eau de"),
    )
    name = "Ember Nine Eau de Parfum"
    wide = "".join(" " if c == " " else chr(ord(c) + 0xFEE0) for c in name)
    products = [
        _product(drawn, wide),
        _product(_pid("z-ember-nine"), "Ember Nine", "TESTHOUSE"),
        _product(_pid("nine-moons"), "Nine Moons"),
        _product(_pid("ember-nine-spray"), "Ember Nine Spray"),
        _product("fragrances|testoil|ember|EDP", "Ember Nine Eau de Parfum", "Testoil"),
    ]
    for letter, name in roads:
        products.append(_product(_pid("road-" + letter), name))
    out = tmp_path / "one.jsonl"
    store = _Store(products, lost=[_pid("ember-nine-spray")])
    _stats(run(*_draw(out), client=store))
    (twins,) = [p["twins"] for p in _written(out) if p["id"] == drawn]
    assert twins == [
        {"id": _pid("z-ember-nine"), "name": "Ember Nine"},
        {"id": _pid("road-f"), "name": "Slate Road Eau de Parfum"},
        {"id": _pid("road-a"), "name": "Cedar Road Eau de"},
        {"id": _pid("road-b"), "name": "North Road de Parfum"},
        {"id": _pid("road-c"), "name": "Linen Road Eau Parfum"},
    ]


def test_match_sample_m39_a_twin_at_another_shop_is_hinted(run, tmp_path):
    _mod()
    here, there = _pid("ember-nine"), _pid("ember-nine-spray")
    products = [_product(here), _product(there, "Ember Nine Spray")]
    sizes = [_size(here + "|50"), _size(there + "|50")]
    offers = [
        _offer("offer-1", here + "|50"),
        _offer("offer-2", there + "|50", BETA),
    ]
    out = tmp_path / "one.jsonl"
    store = _Store(products, sizes, offers)
    stats = _stats(run(*_draw(out, "--shop", ALPHA), client=store))
    assert (stats["frame"], stats["products_with_hint"]) == ("1", "1")
    (product,) = _written(out)
    assert product["id"] == here
    assert product["twins"] == [{"id": there, "name": "Ember Nine Spray"}]


class _Keeper(logging.Handler):
    """A log handler that keeps what it gets."""

    def __init__(self):
        super().__init__(0)
        self.kept = []

    def emit(self, record):
        self.kept.append(record.levelno)


def test_match_sample_m40_the_client_is_made_in_silence(run, maker, tmp_path):
    _mod()
    root, keeper = logging.getLogger(), _Keeper()
    before = root.manager.disable
    root.addHandler(keeper)
    logging.disable(logging.DEBUG)
    try:
        logging.getLogger("invented").warning("heard")
        assert keeper.kept == [logging.WARNING], "the row's own handler is deaf"
        with warnings.catch_warnings(record=True) as told:
            warnings.simplefilter("always")
            maker.noisy = True
            got = run(*_draw(tmp_path / "one.jsonl"))
            assert root.manager.disable == logging.DEBUG
            assert got == _refusal("no_client")
            maker.store = _small(noisy=True)
            _stats(run(*_draw(tmp_path / "two.jsonl")))
            assert root.manager.disable == logging.DEBUG
        assert maker.calls == 2
        assert keeper.kept == [logging.WARNING]
        assert [one for one in told if "invented" in str(one.message)] == []
    finally:
        root.removeHandler(keeper)
        logging.disable(before)


class _Broken:
    """A file that opens and cannot be written."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def write(self, data):
        raise OSError("no room for Testhouse")


def _opener(made):
    """An ``open`` that reads as ever; for writing it gives made, or raises."""

    def fake(path, mode):
        if mode == "rb":
            return open(path, mode)
        if made is None:
            raise OSError("no way to " + str(path))
        return made

    return fake


def test_match_sample_m41_a_failed_write_and_a_part_file(run, monkeypatch, tmp_path):
    mod = _mod()
    source, target = tmp_path / "in.jsonl", tmp_path / "out.csv"
    source.write_bytes(_example())
    drawn = tmp_path / "out.jsonl"
    for made in (None, _Broken()):
        with monkeypatch.context() as patch:
            patch.setattr(mod, "open", _opener(made), raising=False)
            got = run(*_draw(drawn), client=_small())
            assert got == _refusal("out_write_failed")
            got = run("sheet", "--in", source, "--out", target)
            assert got == _refusal("out_write_failed")
    assert not drawn.exists() and not target.exists()
    _stats(run(*_draw(drawn), client=_three()))
    data = drawn.read_bytes()
    source.write_bytes(data[: len(data) // 2])
    code, out, err = run("sheet", "--in", source, "--out", target)
    assert (code, out) == (2, "")
    assert re.fullmatch(r"match sample: file_shape \(line [1-9]\d*\)\n", err), err
    assert not target.exists()
    data = _sheet(run, tmp_path, _example())
    code, out, err = _sum(run, tmp_path, data[: len(data) // 2])
    assert (code, out) == (2, "")
    assert re.fullmatch(r"match sample: [a-z_]+( \([a-z0-9 ]+\))?\n", err), err
    assert "internal_error" not in err


def test_match_sample_m42_the_frozen_line(run, tmp_path):
    _mod()
    pid = _pid("ember")
    name = 'Ember "%s" \U0001f525/' % ARABIC
    seen = "2026-11-02T09:00:00.123456+03:00"
    offer = _offer("offer-1", pid + "|50", amount="25.500", last_seen=seen)
    products = [_product(pid, name, concentration="EDP")]
    out = tmp_path / "one.jsonl"
    _stats(run(*_draw(out), client=_Store(products, [_size(pid + "|50")], [offer])))
    want = (
        r'{"id":"fragrances|testhouse|ember|EDP","brand":"Testhouse","line":null,'
        r'"name":"Ember \"\u0639\u0637\u0631\" \ud83d\udd25/",'
        r'"concentration":"EDP","audience":null,"identity_confidence":"high",'
        r'"twins":[],"sizes":['
        r'{"id":"fragrances|testhouse|ember|EDP|50","size_ml":50,"offers":['
        r'{"id":"offer-1","shop":"alpha.example.test","market":"BH",'
        r'"currency":"BHD","amount":"25.5","price_kind":"list",'
        r'"evidence_rung":"operator","size_ml":null,'
        r'"in_stock":true,"last_seen":"2026-11-02T06:00:00Z",'
        r'"url":"https://alpha.example.test/p/ember"}]}]}'
        "\n"
    )
    line = _fold(out.read_bytes()).partition(b"\n")[2]
    assert line == want.encode("ascii")
    digest = "c5fa783b1a837459a5ee6ba966b04659660a5b310fe678014e9e9658aa275fd7"
    assert hashlib.sha256(line).hexdigest() == digest


def test_match_sample_m43_a_read_over_the_bound(run, monkeypatch, tmp_path):
    mod = _mod()
    monkeypatch.setattr(mod, "FRAME_MAX", 3)
    products = [_product(_pid("item-%02d" % n)) for n in range(1, 5)]
    stats = _stats(run(*_draw(tmp_path / "three.jsonl"), client=_Store(products[:3])))
    assert (stats["frame"], stats["drawn"]) == ("3", "3")
    out = tmp_path / "four.jsonl"
    assert run(*_draw(out), client=_Store(products)) == _refusal("frame_over")
    assert not out.exists()


def test_match_sample_m44_which_mark_wins(run, tmp_path):
    _mod()
    table = (
        "y y . y ? n .",
        "n ? . ? n ? .",
        "? y . y y y .",
        "y ? . . . n .",
        ". . . . . ? .",
        ". . . . . . .",
        "? y . y y ? .",
        "y y . . y n .",
    )
    data = _mark(_sheet(run, tmp_path, _example()), table)
    lines = _summed(_sum(run, tmp_path, data))
    for name, want in (
        ("brand", "yes=1 no=1 cannot=1 empty=0 none=2"),
        ("line", "yes=0 no=0 cannot=3 empty=0 none=2"),
        ("size", "yes=0 no=0 cannot=2 empty=1 none=2"),
        ("price", "yes=0 no=0 cannot=2 empty=1 none=2"),
        ("price_offers", "yes=0 no=0 cannot=4 empty=2 none=0"),
        ("twice", "yes=1 no=1 cannot=2 empty=1 none=0"),
    ):
        assert " %s " % want in lines[name]


def test_match_sample_m45_one_row_alone_lost_its_apostrophe(run, tmp_path):
    _mod()
    rows = _cells(_marked(run, tmp_path))
    place = COLUMNS.index("size_id")
    assert rows[2][place] == rows[3][place] == "'" + _pid("p-one") + "|50"
    rows[2][place] = rows[2][place].removeprefix("'")
    assert _sum(run, tmp_path, _csv(rows)) == (0, EXAMPLE_OUT, "")
    # The other way about, in the cells that tell the products and the high ones.
    rows[2][COLUMNS.index("identity_confidence")] = "'high"
    rows[3][COLUMNS.index("no")] = "'1"
    assert _sum(run, tmp_path, _csv(rows)) == (0, EXAMPLE_OUT, "")


def test_match_sample_m46_a_cell_over_the_bound(run, monkeypatch, tmp_path):
    mod = _mod()

    def private(length):
        url = ("https://%s/" % ALPHA).ljust(length, "a")
        size = _f_size(_pid("ember-nine") + "|50", _f_offer("offer-1", url=url))
        return _private(_f_product(_pid("ember-nine"), size))

    source, target = tmp_path / "one.jsonl", tmp_path / "one.csv"
    source.write_bytes(private(30001))
    got = run("sheet", "--in", source, "--out", target)
    assert got == _refusal("cell_over_bound")
    assert not target.exists()
    data = _sheet(run, tmp_path, private(30000), "two")
    assert _sum(run, tmp_path, data)[0] == 0
    monkeypatch.setattr(mod, "CELL_MAX", 29999)
    assert _sum(run, tmp_path, data) == _refusal("cell_over_bound")


def test_match_sample_m47_a_stock_nobody_knows(run, tmp_path):
    _mod()
    pid, out = _pid("ember-nine"), tmp_path / "one.jsonl"
    offer = _offer("offer-1", pid + "|50", in_stock=None)
    store = _Store([_product(pid)], [_size(pid + "|50")], [offer])
    _stats(run(*_draw(out), client=store))
    (product,) = _written(out)
    assert product["sizes"][0]["offers"][0]["in_stock"] is None
    rows = _cells(_sheet(run, tmp_path, out.read_bytes(), "two"))
    assert rows[2][COLUMNS.index("in_stock")] == "unknown"


def test_match_sample_m48_a_size_with_no_number_stands_first(run, tmp_path):
    _mod()
    pid, out = _pid("ember-nine"), tmp_path / "one.jsonl"
    sizes = [_size(pid + "|100", 100), _size(pid + "|50"), _size(pid + "|x", None)]
    store = _Store([_product(pid)], sizes, [_offer("offer-1", pid + "|50")])
    _stats(run(*_draw(out), client=store))
    (product,) = _written(out)
    assert [size["size_ml"] for size in product["sizes"]] == [None, 50, 100]


def test_match_sample_m49_a_private_file_with_cr_lf(run, tmp_path):
    _mod()
    data = THREE_LINES.encode("ascii")
    other = data.replace(b"\n", b"\r\n")
    assert other != data
    want = _sheet(run, tmp_path, data)
    assert _sheet(run, tmp_path, other, "two") == want


def test_match_sample_m50_a_digit_in_every_text_column(run, tmp_path):
    _mod()
    offer = _f_offer("o-9", shop="9.example.test", market="B1", currency="B2D")
    offer["evidence_rung"] = "r9"
    twin = {"id": "t-9", "name": "Road"}
    more = {"brand": "Testhouse 9", "line": "7", "concentration": "E9"}
    more.update(audience="9", twins=[twin], name="Road 9")
    data = _private(_f_product("p-9", _f_size("s-9", offer), **more))
    cells = dict(zip(COLUMNS, _cells(_sheet(run, tmp_path, data))[2]))
    texts = "product_id brand line name concentration audience size_id offer_id"
    texts += " shop market currency evidence_rung possible_twins"
    bare = [name for name in texts.split() if not cells[name].startswith("'")]
    assert bare == []


def test_match_sample_m51_ids_that_the_sum_would_take_for_one(run, tmp_path):
    _mod()
    pid = _pid("ember-nine")
    source, target = tmp_path / "one.jsonl", tmp_path / "one.csv"
    broken = (
        # Two ids that are one id in the sheet.
        (_f_size("'a"), _f_size("a")),
        (_f_size("a\tb"), _f_size("a b")),
        (_f_size("a", _f_offer("'b"), _f_offer("b")),),
        # An offer id of which nothing is left.
        (_f_size("a", _f_offer("'")),),
    )
    for sizes in broken:
        source.write_bytes(_private(_f_product(pid, *sizes)))
        got = run("sheet", "--in", source, "--out", target)
        assert got == _refusal("file_shape (line 2)"), sizes
        assert not target.exists()
    data = _private(_f_product(pid, _f_size("'a"), _f_size("a b", _f_offer("'b"))))
    rows = _cells(_sheet(run, tmp_path, data, "two"))[2:]
    assert [(row[8], row[10]) for row in rows] == [("'a", ""), ("a b", "'b")]


# ----------------------------------------------------------------------------
# RED: the links, the open marks, the hint, the edges
# ----------------------------------------------------------------------------

FOUR = ("brand_right", "line_right", "size_right", "price_right")
FACTS = ("brand", "line", "size", "price")


def _pair(slug="ember-nine", **more):
    """A product of one size with two offers: two links."""
    pid, offers = _pid(slug), []
    for shop in (ALPHA, BETA):
        offers.append(_f_offer("offer-%s-%s" % (slug, shop[0]), shop=shop))
    return _f_product(pid, _f_size(pid + "|50", *offers), **more)


def _all(rows, mark="y", columns=FOUR):
    return [(row, column, mark) for row in rows for column in columns]


def _counts(line):
    """The five counts of a printed line, as text."""
    return " ".join(pair.partition("=")[2] for pair in line.split(" ")[3:8])


def test_match_sample_m52_every_link_is_judged(run, tmp_path):
    _mod()
    data = _sheet(run, tmp_path, _private(_pair()))
    lines = _summed(_sum(run, tmp_path, _put(data, _all((0, 1)))))
    assert [_counts(lines[name]) for name in FACTS] == ["1 0 0 0 0"] * 4
    # The other link is not marked, cannot be judged, or shows another perfume.
    for mark, want in (("", "0 0 0 1 0"), ("?", "0 0 1 0 0"), ("n", "0 1 0 0 0")):
        for place in (0, 1):
            marks = _all((1 - place,)) + [(place, "brand_right", "y")]
            marks.append((place, "line_right", mark))
            lines = _summed(_sum(run, tmp_path, _put(data, marks)))
            assert _counts(lines["line"]) == want, (mark, place)
            assert " yes=0 " in lines["size"] and " yes=0 " in lines["price"]


def test_match_sample_m53_no_plain_rate_beside_an_open_mark(run, tmp_path):
    _mod()
    data = _private(_pair("p-one"), _pair("p-two"))
    data = _sheet(run, tmp_path, data)
    marks = _all(range(4))
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    for name in FACTS:
        assert " rate=100.0 low=34.2 high=100.0 " in lines[name]
    for mark in ("?", ""):
        for name in FACTS[2:]:
            some = marks + [(3, name + "_right", mark)]
            lines = _summed(_sum(run, tmp_path, _put(data, some)))
            assert " rate=- low=50.0 high=100.0 " in lines[name], (mark, name)
            assert " rate=100.0 " in lines["brand"]
            some += _all((0,), "n", ("price_right", name + "_right"))
            lines = _summed(_sum(run, tmp_path, _put(data, some)))
            assert " rate=- low=0.0 high=50.0 " in lines[name], (mark, name)
    lines = _summed(_sum(run, tmp_path, _put(data, [(0, "stored_twice", "y")])))
    assert " rate=- low=50.0 high=100.0 " in lines["twice"]


def test_match_sample_m54_a_row_with_no_link_takes_no_mark(run, tmp_path):
    _mod()
    one, two = _pid("ember-nine"), _pid("road-moons")
    data = _private(_f_product(one, _f_size(one + "|50")), _f_product(two))
    data = _sheet(run, tmp_path, data)
    for row in (0, 1):
        for column in FOUR:
            for mark in ("y", "n", "?"):
                got = _sum(run, tmp_path, _put(data, [(row, column, mark)]))
                want = "mark_without_subject (cells 1 first row %d)" % (row + 3)
                assert got == _refusal(want), (row, column, mark)
    marks = [(0, "stored_twice", "n"), (1, "stored_twice", "n")]
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    assert [_counts(lines[name]) for name in FACTS] == ["0 0 0 0 2"] * 4
    assert _counts(lines["twice"]) == "0 2 0 0 0"


def test_match_sample_m55_another_perfume_has_no_size_and_no_price(run, tmp_path):
    _mod()
    data = _sheet(run, tmp_path, _private(_pair()))
    marks = _all((0,)) + [(1, "brand_right", "y"), (1, "line_right", "n")]
    for column in FOUR[2:]:
        for mark in ("y", "n", "?"):
            got = _sum(run, tmp_path, _put(data, marks + [(1, column, mark)]))
            assert got == _refusal("mark_without_subject (cells 1 first row 4)")
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    for name in FACTS[2:]:
        assert _counts(lines[name]) == "0 0 0 0 1"
        assert _counts(lines[name + "_offers"]) == "1 0 0 0 1"
    for mark, want in (("n", "0 1 0 0 0"), ("?", "0 0 1 0 0"), ("", "0 0 0 1 0")):
        some = marks + [(0, "price_right", mark)]
        lines = _summed(_sum(run, tmp_path, _put(data, some)))
        assert _counts(lines["price"]) == want


def test_match_sample_m56_a_size_with_no_number_is_not_asked(run, tmp_path):
    _mod()
    pid = _pid("ember-nine")
    sizes = (
        _f_size(pid + "|50", _f_offer("offer-1")),
        _f_size(pid + "|x", _f_offer("offer-2"), size_ml=None),
        _f_size(pid + "|y", size_ml=None),
    )
    data = _sheet(run, tmp_path, _private(_f_product(pid, *sizes)))
    marks = _all((0,)) + _all(
        (1,), columns=("brand_right", "line_right", "price_right")
    )
    for mark in ("y", "n", "?"):
        got = _sum(run, tmp_path, _put(data, marks + [(1, "size_right", mark)]))
        assert got == _refusal("mark_without_subject (cells 1 first row 4)")
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    # The product is not counted as right on the lines size and price.
    assert _counts(lines["size"]) == "0 0 0 0 1"
    assert _counts(lines["size_offers"]) == "1 0 0 0 1"
    assert _counts(lines["price"]) == "0 0 0 0 1"
    assert _counts(lines["price_offers"]) == "1 0 0 0 1"
    assert lines["size_without_ml"] == "[MATCH_SAMPLE] size_without_ml=1"
    # A wrong amount there is still wrong, an open one still open.
    for mark, want in (("n", "0 1 0 0 0"), ("?", "0 0 1 0 0"), ("", "0 0 0 1 0")):
        some = marks + [(1, "price_right", mark)]
        lines = _summed(_sum(run, tmp_path, _put(data, some)))
        assert _counts(lines["price"]) == want


def test_match_sample_m57_no_answer_behind_an_open_link(run, tmp_path):
    _mod()
    data = _sheet(run, tmp_path, _private(_pair()))
    for line, want in (("?", "1 0 1 0 0"), ("", "1 0 0 1 0")):
        marks = _all((0, 1)) + [(1, "line_right", line)]
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        for name in FACTS[2:]:
            assert _counts(lines[name + "_offers"]) == want
        # A wrong size and a wrong price are no settled no there.
        marks += _all((1,), "n", FOUR[2:])
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        for name in FACTS[2:]:
            assert _counts(lines[name + "_offers"]) == want
            assert _counts(lines[name]) == "0" + want[1:]


def test_match_sample_m58_the_high_ones_alone(run, tmp_path):
    _mod()
    products = [_pair("p-one"), _pair("p-two", identity_confidence="low")]
    products.append(_pair("p-three", identity_confidence="medium"))
    data = _sheet(run, tmp_path, _private(*products))
    marks = _all((0, 1)) + _all((2, 3, 4, 5), "n", FOUR[:2])
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    for name in FACTS[:2]:
        assert _counts(lines[name + "_offers"]) == "2 4 0 0 0"
    for name in FACTS:
        assert _counts(lines[name + "_offers_high"]) == "2 0 0 0 0"
        assert " unit=offers " in lines[name + "_offers_high"]


def test_match_sample_m59_the_kinds_of_wrong_links(run, tmp_path):
    _mod()
    pid = _pid("ember-nine")
    offers = [_f_offer("offer-%d" % n) for n in range(9)]
    bare = _f_size(pid + "|x", _f_offer("offer-9"), size_ml=None)
    product = _f_product(pid, _f_size(pid, *offers), bare)
    data = _sheet(run, tmp_path, _private(product))
    marks = _all(range(10), "n", ("line_right",)) + [(9, "wrong_kind", "copy")]
    words = ("strength", "audience", "pack", "set", " Tester ", "COPY", "other", "set")
    for row, word in enumerate(words):
        marks.append((row, "wrong_kind", word))
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    want = "strength=1 audience=1 pack=1 set=2 tester=1 copy=2 other=1 not_given=1"
    assert lines["kinds"] == "[MATCH_SAMPLE] kinds " + want
    got = _sum(run, tmp_path, _put(data, marks + [(8, "wrong_kind", "body")]))
    assert got == _refusal("mark_unknown (cells 1 first row 11)")
    for mark in ("y", "?", ""):
        got = _sum(run, tmp_path, _put(data, marks + [(0, "line_right", mark)]))
        assert got == _refusal("mark_without_subject (cells 1 first row 3)")


def test_match_sample_m60_the_interval_takes_products_as_drawn(run, tmp_path):
    _mod()
    products = []
    for slug, count in (("p-one", 4), ("p-two", 1), ("p-three", 1)):
        offers = [_f_offer("offer-%s-%d" % (slug, n)) for n in range(count)]
        products.append(_f_product(_pid(slug), _f_size(_pid(slug) + "|50", *offers)))
    data = _sheet(run, tmp_path, _private(*products))
    # Six offers, four of them of one product: worth 36 / 18 = 2 drawn units.
    lines = _summed(_sum(run, tmp_path, _put(data, _all(range(6)))))
    assert " rate=100.0 low=34.2 high=100.0 " in lines["price_offers"]
    marks = _all(range(6)) + [(row, "price_right", "n") for row in (0, 1, 4)]
    lines = _summed(_sum(run, tmp_path, _put(data, marks)))
    assert " rate=50.0 low=9.5 high=90.5 " in lines["price_offers"]


def test_match_sample_m61_an_unread_redirect_table_is_said(run, tmp_path):
    _mod()
    note = "The table of merged-away products was not read: a product that is already"
    note += " merged away can be in this sample, and a pair that is already joined can"
    note += " count as stored twice."
    cases = (({}, None, "read"), ({REDIRECTS: _ApiError("42P01")}, note, "missing"))
    for fail, want, word in cases:
        out = tmp_path / (word + ".jsonl")
        _stats(run(*_draw(out), client=_small(fail=fail)))
        data = out.read_bytes()
        head = json.loads(data.splitlines()[0])
        assert head.get("redirects_note", "nothing") == want
        sheet = _sheet(run, tmp_path, data, word + "-sheet")
        assert " redirects=%s digest=" % word in _cells(sheet)[0][0]
        lines = _summed(_sum(run, tmp_path, sheet))
        assert lines["sum"].endswith(" redirects=" + word)
    source = tmp_path / "other.jsonl"
    source.write_bytes(_private(_pair(), redirects_note="Nothing to see."))
    got = run("sheet", "--in", source, "--out", tmp_path / "other.csv")
    assert got == _refusal("file_shape (line 1)")


def _twins_of(run, folder, products):
    """The hinted ids of every product, when all of them are drawn."""
    out = folder / ("%d.jsonl" % len(list(folder.iterdir())))
    _stats(run(*_draw(out), client=_Store(products)))
    return {p["id"]: [twin["id"] for twin in p["twins"]] for p in _written(out)}


def test_match_sample_m62_one_word_is_enough_for_a_name_of_one(run, tmp_path):
    _mod()
    names = (
        ("a", "Ember"),
        ("b", "EMBER"),
        ("c", "Ember Nine Road"),
        ("d", "Road Moons"),
        ("e", "***"),
        ("f", "***"),
    )
    products = [_product(_pid(slug), name) for slug, name in names]
    twins = _twins_of(run, tmp_path, products)
    want = {"a": "bc", "b": "ac", "c": "ab", "d": "", "e": "", "f": ""}
    assert twins == {_pid(s): [_pid(one) for one in want[s]] for s in want}


def test_match_sample_m63_the_house_comes_from_the_id(run, tmp_path):
    _mod()
    name, start = "Ember Nine", "fragrances|"
    products = [
        _product(start + "testhouse|a|EDP", name, "Testhouse"),
        _product(start + "testhouse|b|EDP", name, "House of Test"),
        _product(start + "testoil|c|EDP", name, "Testhouse"),
        # No house in the id: the brand's words, or the brand as it stands.
        _product(start + "|d|EDP", name, "Test-House"),
        _product(start + "|e|EDP", name, "TEST HOUSE"),
        _product(start + "|f|EDP", name, "***"),
        _product(start + "|g|EDP", name, "***"),
        _product(start + "|h|EDP", name, "+++"),
    ]
    twins = _twins_of(run, tmp_path, products)
    short = {pid[-5]: "".join(one[-5] for one in ids) for pid, ids in twins.items()}
    want = {"a": "b", "b": "a", "c": "", "d": "e", "e": "d", "f": "g", "g": "f"}
    assert short == dict(want, h="")


def test_match_sample_m64_two_offers_in_one_place(run, tmp_path):
    _mod()
    pid, out = _pid("ember-nine"), tmp_path / "one.jsonl"
    first = _offer("offer-1", pid + "|50")
    for number, more in enumerate(({"market": "SA"}, {"observed_currency": "USD"})):
        store = _Store(
            [_product(pid)],
            [_size(pid + "|50")],
            [first, _offer("offer-2", pid + "|50", **more)],
        )
        got = run(*_draw(tmp_path / ("%d.jsonl" % number)), client=store)
        assert _stats(got)["offers"] == "2"
    second = _offer(
        "offer-2", pid + "|50", amount=27, canonical_url="https://x.example.test/"
    )
    store = _Store([_product(pid)], [_size(pid + "|50")], [first, second])
    assert run(*_draw(out), client=store) == _refusal("store_moved")
    assert not out.exists()


def test_match_sample_m65_other_spellings_of_an_output_path(run, maker, tmp_path):
    _mod()
    kept, source = tmp_path / "kept.jsonl", tmp_path / "in.jsonl"
    kept.write_bytes(b"kept")
    source.write_bytes(_example())
    maker.store = _small()
    new = str(tmp_path / "new.jsonl")
    before = sorted(tmp_path.iterdir())
    forms = ["\\\\?\\" + new, "\\\\.\\" + new, "//?/" + new, "//./" + new]
    # The two prefixes without a colon.
    forms += ["\\\\.\\pipe\\x", "//./x", "//?/x"]
    forms += ["\\??\\" + new, str(kept) + ":more", new + ":more", new + "::$DATA"]
    for out in forms:
        assert run(*_draw(out)) == _refusal("bad_argument"), out
        got = run("sheet", "--in", source, "--out", out)
        assert got == _refusal("bad_argument"), out
    assert maker.calls == 0
    assert kept.read_bytes() == b"kept" and sorted(tmp_path.iterdir()) == before
    _stats(run(*_draw(new)))


def test_match_sample_m66_a_hundred_ids_and_the_page_key(run, tmp_path):
    _mod()

    def longest(ids, *more):
        products, sizes = [], []
        for pid in ids:
            products.append(_product(pid, "Road"))
            sizes.append(_size(pid + "|5"))
        offers = [_offer("offer-" + size["id"], size["id"]) for size in sizes]
        store = _Store(products, sizes, offers)
        out = tmp_path / ("%d.jsonl" % len(ids))
        _stats(run(*_draw(out, "--n", 2000, *more), client=store))
        most = {}
        for ask in store.asks:
            rest = ["select=", ask.one("select")[0].replace(",", "%2C"), "&limit=500"]
            rest += [
                "&order=",
                ask.one("order")[0],
                ".asc&",
                ask.one("order")[0],
                "=gt.",
            ]
            if ask.one("eq"):
                rest += ["&", ask.one("eq")[0], "=eq.", ask.one("eq")[1]]
            if ask.one("in_"):
                column, batch = ask.one("in_")
                rest += ["&", column, "=in.%28%29"]
                assert len(batch) == 1 or sum(_cost(one) for one in batch) <= 5000
                place = (ask.table, column)
                most[place] = max(len(batch), most.get(place, 0))
            assert len("".join(rest)) < 500
        return most

    most = longest(["fragrances|h|i-%03d" % n for n in range(150)], "--shop", ALPHA)
    assert set(most.values()) == {100} and len(most) == 4
    # 49 ids of 100 characters and the longest once more are 5,000: no room is left
    # for what a page key adds, so one id goes on to the next list.
    ids = ["fragrances|h|i-%02d" % n + "a" * 70 for n in range(49)]
    assert {_cost(pid) for pid in ids} == {100}
    assert longest(ids)[(PRODUCTS, "id")] == 48


def test_match_sample_m67_every_twin_stands_in_the_sheet(run, tmp_path):
    _mod()
    twins = [{"id": _pid("t-" + c), "name": "Road " + c.upper()} for c in "abcde"]
    for count in (2, 5):
        product = _f_product(_pid("ember-nine"), twins=twins[:count])
        data = _sheet(run, tmp_path, _private(product), "twins-%d" % count)
        row = dict(zip(COLUMNS, _cells(data)[2]))
        want = ["%s = %s" % (twin["id"], twin["name"]) for twin in twins[:count]]
        assert row["possible_twins"] == " ; ".join(want)


def test_match_sample_m68_another_spelling_of_the_private_file(run, tmp_path):
    _mod()
    name = '%s, "Ember"' % ARABIC
    objects = [_f_head(1, material="other"), _pair(name=name)]
    lines = []
    for item in objects:
        item = dict(reversed(list(item.items())))
        lines.append(json.dumps(item, ensure_ascii=False))
    data = _sheet(run, tmp_path, "\n".join(lines).encode("utf-8"))
    assert _cells(data)[2][4] == name
    lines = _summed(_sum(run, tmp_path, _put(data, _all((0, 1)))))
    assert _counts(lines["price"]) == "1 0 0 0 0"


def test_match_sample_m69_values_and_files_that_are_refused(run, monkeypatch, tmp_path):
    mod = _mod()
    out, pid = tmp_path / "new.jsonl", _pid("ember-nine")
    want = _refusal("store_read_failed (row_shape)")
    for amount in (0, -1, "NaN", "Infinity", "x", True, None, 0.0004, 10**11):
        offer = _offer("offer-1", pid + "|50", amount=amount)
        store = _Store([_product(pid)], [_size(pid + "|50")], [offer])
        got = run(*_draw(out), client=store)
        assert got == want, (amount, got)
    bent = _small(bend=_bend(PRODUCTS, lambda batch, page: [5] + page))
    assert run(*_draw(out), client=bent) == want
    broken = _Store([_product(pid, "Ember \ud800")])
    assert run(*_draw(out), client=broken) == want
    assert not out.exists()
    source, target = tmp_path / "in.jsonl", tmp_path / "out.csv"
    data = _example()
    source.write_bytes(data.replace(b"Ember", b"Emb\xff\xfe"))
    refused = _refusal("file_unreadable")
    assert run("sheet", "--in", source, "--out", target) == refused
    source.write_bytes(data)
    with monkeypatch.context() as patch:
        patch.setattr(mod, "FILE_BYTES", len(data) - 1)
        assert run("sheet", "--in", source, "--out", target) == refused
        assert not target.exists()
        patch.setattr(mod, "FILE_BYTES", len(data))
        assert run("sheet", "--in", source, "--out", target)[0] == 0
    rows = _cells(target.read_bytes())
    assert _sum(run, tmp_path, _csv(rows[:1])) == _refusal("sheet_header")
    assert _sum(run, tmp_path, b"") == _refusal("sheet_header")
    # A field past the bound of the standard reader: this is no sheet of ours.
    assert _sum(run, tmp_path, b"a" * 200000) == refused


def test_match_sample_m70_the_confidence_and_the_rung(run, tmp_path):
    _mod()
    source, target = tmp_path / "one.jsonl", tmp_path / "one.csv"
    other = {"material": "other", "seed": None, "frame": None, "asked": None}

    def made(confidence, rung, **head):
        pid = _pid("ember-nine")
        size = _f_size(pid + "|50", _f_offer("offer-1", evidence_rung=rung))
        product = _f_product(pid, size, identity_confidence=confidence)
        source.write_bytes(_private(product, **head))
        return run("sheet", "--in", source, "--out", target)

    refused = _refusal("file_shape (line 2)")
    for confidence, rung in ((None, "operator"), ("high", None), ("High", "operator")):
        assert made(confidence, rung) == refused
    assert made("sure", "operator", **other) == refused
    assert made("high", "", **other) == refused
    assert not target.exists()
    assert made(None, None, **other)[0] == 0
    row = dict(zip(COLUMNS, _cells(target.read_bytes())[2]))
    assert (row["identity_confidence"], row["evidence_rung"]) == ("", "")
    store = _Store([_product(_pid("ember-nine"), identity_confidence="sure")])
    got = run(*_draw(tmp_path / "new.jsonl"), client=store)
    assert got == _refusal("store_read_failed (row_shape)")


def test_match_sample_m71_the_rarest_word_of_this_house(run, tmp_path):
    _mod()
    names = [("x", "Ember Nine")]
    names += [("y-" + c, "Slate Road " + c.upper()) for c in "abcde"]
    products = [_product(_pid("drawn"), "Ember Nine Slate Road")]
    products += [_product(_pid(slug), name) for slug, name in names]
    # Another house, first in the list, uses the two words often: not counted.
    for number in range(12):
        pid = "fragrances|a|o-%02d|EDP" % number
        products.append(_product(pid, "Ember Nine", "A"))
    twins = _twins_of(run, tmp_path, products)[_pid("drawn")]
    assert twins == [_pid(slug) for slug in ("x", "y-a", "y-b", "y-c", "y-d")]


def test_match_sample_m72_marks_that_contradict_each_other(run, tmp_path):
    _mod()
    data = _sheet(run, tmp_path, _private(_pair()))
    cases = (
        ("n y . . .", "brand_right n line_right y"),
        ("n . . . y", "brand_right n price_right y"),
        ("n ? . y y", "brand_right n price_right y"),
        ("n n strength . .", "brand_right n wrong_kind strength"),
        ("n n audience . .", "brand_right n wrong_kind audience"),
        ("y y . n y", "size_right n price_right y"),
        ("? . . n y", "size_right n price_right y"),
    )
    for words, want in cases:
        got = _sum(run, tmp_path, _mark(data, (". . . . .", words)))
        assert got == _refusal(
            "marks_contradict (pairs 1 first row 4 %s)" % want
        ), words
    got = _sum(run, tmp_path, _mark(data, ("y y . n y", "n y . y y")))
    want = "marks_contradict (pairs 3 first row 3 size_right n price_right y)"
    assert got == _refusal(want)
    # These can stand together.
    fine = [
        "n n %s . ." % kind for kind in (".", "pack", "set", "tester", "copy", "other")
    ]
    fine += ["y n strength . .", "? n audience . .", "n ? . y n", "n . . n ."]
    fine += ["y y . y n", "y y . n n", "y y . n ?", "y y . ? y"]
    for words in fine:
        _summed(_sum(run, tmp_path, _mark(data, (". . . . .", words))))


def test_match_sample_m73_a_right_mark_behind_an_open_one(run, tmp_path):
    _mod()
    data = _sheet(run, tmp_path, _private(_pair()))
    for mark, want in (("?", "0 0 1 0 0"), ("", "0 0 0 1 0")):
        # The brand holds back the line, the size and the price of its link.
        marks = _all((0, 1)) + [(1, "brand_right", mark)]
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        for name in FACTS:
            assert _counts(lines[name]) == want, (mark, name)
            assert _counts(lines[name + "_offers"]) == "1" + want[1:], (mark, name)
        # A size and a price marked n are held back with them.
        marks += _all((1,), "n", FOUR[2:])
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        assert [_counts(lines[name]) for name in FACTS] == [want] * 4
        # The size holds back a right price, not a wrong one.
        marks = _all((0, 1)) + [(1, "size_right", mark)]
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        assert [_counts(lines[name]) for name in FACTS[:2]] == ["1 0 0 0 0"] * 2
        assert [_counts(lines[name]) for name in FACTS[2:]] == [want] * 2
        marks.append((1, "price_right", "n"))
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        assert _counts(lines["price"]) == "0 1 0 0 0"
        # Another perfume is another perfume, whatever its brand.
        marks = _all((0,)) + [(1, "brand_right", mark), (1, "line_right", "n")]
        lines = _summed(_sum(run, tmp_path, _put(data, marks)))
        assert _counts(lines["line"]) == "0 1 0 0 0"


def test_match_sample_m74_a_wrong_price_behind_an_open_link(run, tmp_path):
    _mod()
    products = []
    for slug in ("p-one", "p-two"):
        size = _f_size(_pid(slug) + "|50", _f_offer("offer-" + slug))
        products.append(_f_product(_pid(slug), size))
    data = _sheet(run, tmp_path, _private(*products))
    lines = _summed(_sum(run, tmp_path, _mark(data, ("y y . y y", "y ? . n n"))))
    for name in FACTS[2:]:
        want = "1 0 1 0 0 - 50.0 100.0 open 50.0 100.0"
        assert lines[name] == _line(name, want)
        want = "1 0 1 0 0 100.0 20.7 100.0 wilson 50.0 100.0"
        assert lines[name + "_offers"] == _line(name + "_offers", want, "offers")


def test_match_sample_m75_a_size_with_no_link_is_counted(run, tmp_path):
    _mod()
    pid = _pid("ember-nine")
    sizes = [_f_size(pid + "|50", _f_offer("offer-1"), _f_offer("offer-2"))]
    sizes += [_f_size(pid + "|100", size_ml=100), _f_size(pid + "|x", size_ml=None)]
    data = _private(_f_product(pid, *sizes), _f_product(_pid("road-moons")))
    data = _sheet(run, tmp_path, data)
    lines = _summed(_sum(run, tmp_path, _put(data, _all((0, 1)))))
    assert lines.get("size_without_link") == "[MATCH_SAMPLE] size_without_link=2"
    assert lines["size_without_ml"] == "[MATCH_SAMPLE] size_without_ml=0"
    assert _counts(lines["size"]) == _counts(lines["price"]) == "1 0 0 0 1"


# ----------------------------------------------------------------------------
# CONTROL
# ----------------------------------------------------------------------------


def test_match_sample_k01_the_relation_constants():
    common = importlib.import_module("scripts.kb_seed_common")
    baseline = importlib.import_module("scripts.kb_baseline")
    coverage = importlib.import_module("scripts.cron_kb_coverage")
    assert common.KB_PRODUCTS_TABLE == PRODUCTS
    assert common.KB_VARIANTS_TABLE == VARIANTS
    assert baseline.KB_PRODUCT_REDIRECTS_TABLE == REDIRECTS
    assert coverage.KB_OFFERS_LATEST_VIEW == LATEST


def test_match_sample_k02_the_client_encodes_an_id(monkeypatch):
    httpx = importlib.import_module("httpx")
    postgrest = importlib.import_module("postgrest")
    seen = []

    def handle(self, request):
        seen.append(request)
        return httpx.Response(200, json=[], request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    client = postgrest.SyncPostgrestClient("http://store.example.test/rest/v1")
    pid = "fragrances|testhouse|ember+nine " + ARABIC + "|EDP"
    other = "fragrances|testhouse|road+moons|EDP"
    query = client.from_(VARIANTS).select("id").in_("product_id", [pid, other])
    query.gt("id", pid + "|50").order("id").limit(500).execute()
    (request,) = seen
    assert request.method == "GET"
    params = dict(request.url.params.multi_items())
    assert params["id"].replace('"', "") == "gt.%s|50" % pid
    assert params["product_id"].replace('"', "") == "in.(%s,%s)" % (pid, other)


def test_match_sample_k03_no_deploy_file_watches_the_new_files():
    files = sorted(ROOT.glob("railway*.json"))
    assert files, "no deploy file is found"
    watched, hits = 0, []
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        patterns = (data.get("build") or {}).get("watchPatterns") or []
        watched += len(patterns)
        for pattern in patterns:
            for rel in (SCRIPT_REL, TEST_REL):
                if fnmatch.fnmatch(rel, pattern):
                    hits.append((path.name, pattern, rel))
    assert watched, "no watch list is found"
    assert hits == []


def test_match_sample_k04_the_columns_stand_in_the_migrations():
    folder = ROOT / "migrations"
    core = (folder / "045_kb_core.sql").read_text(encoding="utf-8")
    ground = (folder / "056_ck0a_safe_ground.sql").read_text(encoding="utf-8")
    table = "CREATE TABLE IF NOT EXISTS public.%s ("
    view = "CREATE OR REPLACE VIEW public.%s\n"
    offer = "id variant_id merchant_id market amount observed_currency size_ml"
    offer += " evidence_rung list_vs_sale in_stock last_seen canonical_url"
    product = "id brand line name concentration audience identity_confidence"
    wanted = (
        (core, table % PRODUCTS, product, " "),
        (core, table % VARIANTS, "id product_id size_ml", " "),
        (core, view % LATEST, offer, ","),
        (ground, table % REDIRECTS, "from_product_id", " "),
    )
    for text, start, columns, after in wanted:
        text = text.replace("\r\n", "\n")
        assert text.count(start) == 1, start
        body = text.partition(start)[2].partition(";\n")[0]
        lines = [line.strip().removeprefix("o.") for line in body.split("\n")]
        for column in columns.split():
            found = [line for line in lines if (line + ",").startswith(column + after)]
            assert found, (start, column)
