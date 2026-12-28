"""The job that runs the migration texts on PostgreSQL 17 keeps its promises.

It starts by hand or on a pull request that touches migrations, reads the repository and
nothing else, holds no secret, runs one image pinned by its digest and names no outside
address. A failure makes it red. Every text from 056 on has its rollback, and the saved
answers stand for the texts that the job knows.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "migrations-pg17.yml"
HERE = ROOT / "tests" / "pg17"
PARTS = ["run.sh", "base.sql", "catalog.sql", "after_060.sql"]
FILES = [WORKFLOW] + [HERE / part for part in PARTS]


def _text(path):
    return path.read_text(encoding="utf-8")


def _flow():
    return yaml.safe_load(_text(WORKFLOW))


def _job():
    (job,) = _flow()["jobs"].values()
    return job


def test_starts_only_by_hand_or_on_a_pull_request_that_touches_migrations():
    assert _flow()[True] == {  # yaml 1.1 reads the word on as true
        "workflow_dispatch": None,
        "pull_request": {
            "paths": [
                "migrations/**",
                "docs/investigations/**/APPLY_*_CHECK.sql",
                "tests/pg17/**",
                ".github/workflows/migrations-pg17.yml",
            ]
        },
    }


def test_reads_the_repository_and_holds_no_secret():
    assert _flow()["permissions"] == {"contents": "read"}
    for path in FILES:
        assert "secrets" not in _text(path), path.name
        assert "github.token" not in _text(path), path.name


def test_one_job_with_two_steps_and_nothing_else():
    assert set(_flow()) == {"name", True, "permissions", "concurrency", "jobs"}
    job = _job()
    assert set(job) == {"runs-on", "timeout-minutes", "env", "steps"}
    first, second = job["steps"]
    assert first == {
        "uses": "actions/checkout@v4",
        "with": {"persist-credentials": False},
    }
    assert set(second) == {"name", "run"}
    assert second["run"] == "bash tests/pg17/run.sh"


def test_a_failure_makes_the_script_red():
    script = _text(HERE / "run.sh")
    lines = [line.strip() for line in script.splitlines()]
    assert [line for line in lines if re.match(r"(set|trap|exit|return)\b", line)] == [
        "set -euo pipefail",
        """trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT""",
    ]
    assert re.findall(r"\bexit\b.*", script) == ["exit 1; }"]
    assert re.findall(r"\|\| *(?:true|:)", script) == ["|| true"]
    assert script.count("ON_ERROR_STOP") == 1
    for line, times in [
        ("""stop() { echo "$*"; exit 1; }""", 1),
        ("""same() { diff "$OUT/$1" "$OUT/$2" || stop "$3"; }""", 1),
        ("""if [ -z "$file" ]; then stop "$1 has no check file"; fi""", 1),
        ("""db < "migrations/$f\"""", 2),  # the first time and the last
        ("""db < "$HERE/after_060.sql" >/dev/null""", 1),
        ("""db < "migrations/rollback/$f\"""", 1),
    ]:
        assert lines.count(line) == times, line
    assert len([line for line in lines if line.startswith("same ")]) == 7


def test_the_server_is_the_pinned_image_inside_the_job():
    pinned = r"supabase/postgres:17\.[0-9.]+@sha256:[0-9a-f]{64}"
    assert set(_job()["env"]) == {"PG17_IMAGE"}
    assert re.fullmatch(pinned, _job()["env"]["PG17_IMAGE"])
    script = _text(HERE / "run.sh")
    assert re.findall(r"docker (?:run|exec|pull) .*", script) == [
        'docker exec -i "$NAME" psql -h 127.0.0.1 -U postgres -d postgres -X -q'
        ' -v ON_ERROR_STOP=1 "$@"; }',
        'docker pull -q "$PG17_IMAGE" || { sleep 20; docker pull -q "$PG17_IMAGE"; }',
        'docker run -d --name "$NAME" -e POSTGRES_PASSWORD="$(openssl rand -hex 24)"'
        ' "$PG17_IMAGE" >/dev/null',
    ]


def test_names_no_address_but_the_invented_shop():
    for path in FILES:
        hosts = re.findall(r"https?://([^/\s'\"]+)", _text(path))
        assert all(host.endswith(".example.test") for host in hosts), path.name


def test_every_text_has_its_rollback():
    texts = [p.name for p in (ROOT / "migrations").glob("[0-9][0-9][0-9]_*.sql")]
    ours = [name for name in texts if name >= "056"]
    assert len(ours) >= 5
    for name in ours:
        assert (ROOT / "migrations" / "rollback" / name).is_file(), name


def test_the_saved_answers_stand_for_the_texts_that_the_job_knows():
    """A new text brings its own answers; until they are saved the job itself is red."""
    lines = _text(HERE / "expected_checks.tsv").splitlines()
    rows = [line.split("\t") for line in lines]
    assert all(len(row) == 6 for row in rows)
    texts = {}
    for row in rows:
        texts.setdefault(row[1], set()).add(row[0])
    assert set(texts) == {"before", "after", "gone", "new", "twice"}
    assert texts["before"] == texts["after"] >= {"056", "058", "059", "060", "062"}
    assert texts["new"] == texts["twice"] >= {"056", "057", "058", "059", "060", "062"}
