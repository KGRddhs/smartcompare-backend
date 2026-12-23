#!/usr/bin/env bash
# The migration texts from 056 on, on a fresh PostgreSQL 17 with invented rows. Each text answers with its check file,
# before and after, and with the lines that it takes out of the catalog and brings into it. A second run must change
# nothing or be refused. The new functions are called. Each rollback must give back the state from before its text; then
# every text must go in once more. Needs docker and the image's name in PG17_IMAGE (see the workflow).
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

# catalog NAME: keeps the listing of schema public. same A B WORDS: stops with these words when two files differ.
catalog() { db -A -t -F $'\t' < "$HERE/catalog.sql" | sort > "$OUT/$1"; }
same() { diff "$OUT/$1" "$OUT/$2" || stop "$3"; }

# ask NUMBER MOMENT: keeps the answers of a text's check file, one line a fact: section, object, fact, value. None: no file.
ask() {
  local file
  file=$(find docs/investigations -name "APPLY_$1_CHECK.sql")
  if [ -z "$file" ]; then echo "$1 has no check file"; : > "$OUT/$1.$2"; return; fi
  db -A -t -F $'\t' < "$file" > "$OUT/$1.$2"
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
  catalog "$n.now"
  ask "$n" after
  if cmp -s "$OUT/$n.old" "$OUT/$n.now"; then stop "$f leaves the catalog as it was"; fi
  comm -23 "$OUT/$n.old" "$OUT/$n.now" > "$OUT/$n.gone"
  comm -13 "$OUT/$n.old" "$OUT/$n.now" > "$OUT/$n.new"
  # the answer to a second run: "passes", or the words of its refusal
  if words=$(db < "migrations/$f" 2>&1 >/dev/null); then words=passes; else words=$(sed -n '0,/ERROR: /s/.*ERROR: *//p' <<< "$words"); fi
  printf 'second run\t%s\twithout a rollback\t%s\n' "$f" "$words" > "$OUT/$n.twice"
  catalog "$n.again"
  ask "$n" still
  same "$n.now" "$n.again" "a second run of $n changes the catalog"
  same "$n.after" "$n.still" "after a second run the check file of $n answers otherwise"
done
catalog all

say "the calls"
db < "$HERE/after_060.sql" >/dev/null

for f in $(texts | sort -r); do
  n=${f%%_*}
  say "back $f"
  db < "migrations/rollback/$f"
  catalog "$n.left"
  if [ "$n" = 057 ]; then
    # Its header says that it leaves the function of 036: shown, held against the text of 036, then taken away.
    # A rollback that leaves nothing would need none of this: this part goes with it.
    comm -13 "$OUT/057.old" "$OUT/057.left"
    db < migrations/rollback/036_home_savings_aggregate.sql
    db < migrations/036_home_savings_aggregate.sql
    catalog 036
    same 036 057.left "the rollback of 057 does not leave the function of 036"
    db < migrations/rollback/036_home_savings_aggregate.sql
    catalog 057.left
  fi
  same "$n.old" "$n.left" "the rollback of $n does not give back the catalog before the text"
  ask "$n" back
  same "$n.before" "$n.back" "after its rollback the check file of $n answers otherwise"
done

for f in $(texts); do
  say "again $f"
  db < "migrations/$f"
done
catalog again
same all again "the second time the texts leave another catalog"

say "the answers"
# the row fingerprints of 056 are left out here: they change with every run, for the rows carry the time they were made
for p in "$OUT"/*.before "$OUT"/*.after "$OUT"/*.gone "$OUT"/*.new "$OUT"/*.twice; do
  m=$(basename "$p")
  sed "s/^/${m%.*}\t${m#*.}\t/" "$p"
done | grep -v $'^056\t[a-z]*\tK05 kb_row_fingerprints' | sort > "$OUT/answers"
if ! diff <(sort "$HERE/expected_checks.tsv") "$OUT/answers"; then
  echo "The answers are not the saved ones. For a new text: read them against its header and the header of its check file,"
  stop "then save them in $HERE/expected_checks.tsv."
fi
echo "all $(wc -l < "$OUT/answers") answers as saved"
