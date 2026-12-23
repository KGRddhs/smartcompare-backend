#!/usr/bin/env bash
# The migration texts from 056 on, on a fresh PostgreSQL 17 with invented rows: each text must change the catalog and
# its check file must answer as saved; the new functions are called; each rollback must give back the state before its
# text; then every text must go in once more. Needs docker and the image's name in PG17_IMAGE (see the workflow).
# A new text joins by its number; what it needs beyond 045 and 052 goes into base.sql.
set -euo pipefail
export LC_ALL=C
cd "$(dirname "$0")/../.."
NAME=migrations-pg17
HERE=tests/pg17
OUT=$(mktemp -d)
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT

db() { docker exec -i "$NAME" psql -h 127.0.0.1 -U postgres -d postgres -X -q -v ON_ERROR_STOP=1 "$@"; }
say() { printf '\n== %s\n' "$*"; }
stop() { echo "$*"; exit 1; }
texts() { ls migrations | awk '/^[0-9][0-9][0-9]_.*[.]sql$/ && $0 >= "056"'; }
check() { find docs/investigations -name "APPLY_$1_CHECK.sql"; }

# catalog NAME: keeps the listing of schema public. same A B WORDS: stops with these words when two files differ.
catalog() { db -A -t -F $'\t' < "$HERE/catalog.sql" | sort > "$OUT/$1"; }
same() { diff "$OUT/$1" "$OUT/$2" || stop "$3"; }

# ask NUMBER MOMENT: keeps the answers of a text's check file, one line a fact: section, object, fact, value.
ask() {
  if [ -z "$(check "$1")" ]; then return; fi
  db -A -t -F $'\t' < "$(check "$1")" > "$OUT/$1.$2"
  if [ ! -s "$OUT/$1.$2" ]; then stop "the check file of $1 answered nothing"; fi
}

say "start"
docker run -d --name "$NAME" -e POSTGRES_PASSWORD="$(openssl rand -hex 24)" "$PG17_IMAGE" >/dev/null
for i in $(seq 1 90); do
  if db -c 'select 1' >/dev/null 2>&1; then break; fi
  if [ "$i" -eq 90 ]; then docker logs "$NAME" 2>&1 | tail -40; stop "the server did not start"; fi
  sleep 2
done
db -A -t -c "select 'server ' || current_setting('server_version') || ', superuser ' || current_setting('is_superuser')"

say "base: 045, 052, base.sql; the catalog before the first text"
db < migrations/045_kb_core.sql
db < migrations/052_kb_brands.sql
db < "$HERE/base.sql"
catalog base
cat "$OUT/base"

for f in $(texts); do
  n=${f%%_*}
  say "up $f"
  catalog "$n.old"
  ask "$n" before
  db < "migrations/$f"
  catalog "$n.new"
  ask "$n" after
  if cmp -s "$OUT/$n.old" "$OUT/$n.new"; then stop "$f leaves the catalog as it was"; fi
  # a text without a check file answers with the lines that it brings into the catalog
  if [ -z "$(check "$n")" ]; then comm -13 "$OUT/$n.old" "$OUT/$n.new" > "$OUT/$n.after"; fi
done
catalog all

say "the calls"
db < "$HERE/after_060.sql" >/dev/null

for f in $(texts | sort -r); do
  n=${f%%_*}
  say "back $f"
  db < "migrations/rollback/$f"
  catalog "$n.left"
  if [ "$n" = 057 ] && ! cmp -s "$OUT/057.old" "$OUT/057.left"; then
    # its header says that it leaves the function of 036: held against the text of 036, then taken away
    comm -13 "$OUT/057.old" "$OUT/057.left"
    db < migrations/rollback/036_home_savings_aggregate.sql
    db < migrations/036_home_savings_aggregate.sql
    catalog 036
    same 057.left 036 "the rollback of 057 leaves something else than the function of 036"
    db < migrations/rollback/036_home_savings_aggregate.sql
    catalog 057.left
  fi
  same "$n.old" "$n.left" "the rollback of $n does not give back the catalog before the text"
  ask "$n" back
  if [ -f "$OUT/$n.back" ]; then same "$n.before" "$n.back" "after its rollback the check file of $n answers otherwise"; fi
done

for f in $(texts); do
  say "again $f"
  db < "migrations/$f"
done
catalog again
same all again "the second time the texts leave another catalog"

say "the answers"
# the row fingerprints of 056 are left out here: they change with every run, for the rows carry the time they were made
for p in "$OUT"/*.before "$OUT"/*.after; do
  m=$(basename "$p")
  sed "s/^/${m%.*}\t${m#*.}\t/" "$p"
done | grep -v $'^056\t[a-z]*\tK05 kb_row_fingerprints' | sort > "$OUT/answers"
if ! diff <(sort "$HERE/expected_checks.tsv") "$OUT/answers"; then
  echo "The answers are not the saved ones. For a new text: read them against the header of its check file,"
  stop "then save them in $HERE/expected_checks.tsv."
fi
echo "all $(wc -l < "$OUT/answers") answers as saved"
