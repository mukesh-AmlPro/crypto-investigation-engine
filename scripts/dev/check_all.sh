#!/bin/bash
# Everything that must pass before a pull request: both halves of the backend suite at once, all interface tests, secret scan, inventory, tracker and whitespace.
# Prints CHECK-OK only when every part passed. Two processes, because the usual machine has two cores.
set -u; cd "$(dirname "$0")/../.." || exit 1
out=$(mktemp -d); started=$SECONDS
ls backend/tests/test_*.py | sed 's#^backend/##' > "$out/files"
for i in 0 1; do
  (cd backend && AMLPRO_CASES_DB_PATH="$out/$i.sqlite3" timeout 900 "${PYTHON:-python}" -m pytest -q -p no:cacheprovider $(awk "NR%2==$i" "$out/files") > "$out/p$i.log" 2>&1) &
done; wait
if grep -qE '[0-9]+ (failed|error)' "$out"/p?.log; then grep -hE '^(FAILED|ERROR|E  )' "$out"/p?.log | head -30; echo CHECK-FAILED; exit 1; fi
[ "$(tail -qn1 "$out/p0.log" "$out/p1.log" | grep -c passed)" = 2 ] || { tail -n3 "$out"/p?.log; echo CHECK-INCOMPLETE; exit 1; }
node --test scripts/tests/*.cjs > "$out/node" 2>&1 || { grep -E '^not ok|error: ' "$out/node" | head -20; echo CHECK-FAILED; exit 1; }
"${PYTHON:-python}" backend/scripts/secret_scan.py || { echo CHECK-FAILED; exit 1; }
"${PYTHON:-python}" scripts/third_party_inventory.py --check > "$out/inv" 2>&1 || { tail -n5 "$out/inv"; echo CHECK-FAILED; exit 1; }
"${PYTHON:-python}" scripts/roadmap.py --check || { echo CHECK-FAILED; exit 1; }
git diff --check || { echo CHECK-FAILED; exit 1; }
tail -qn1 "$out/p0.log" "$out/p1.log"; rm -rf "$out"; echo "CHECK-OK in $((SECONDS-started)) s"
