#!/bin/sh
# End-to-end check of a built executable (or "python -m exactly") with the sample files.
# Usage: scripts/smoke_test.sh [path-to-exactly]
# Exit code 0 = every step behaved as expected.
set -u
EXE="${1:-dist/exactly}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
FAILED=0

# step NAME EXPECTED_EXIT COMMAND...
step() {
    name="$1"; expected="$2"; shift 2
    "$@" >"$WORK/out.txt" 2>&1
    code=$?
    if [ "$code" -eq "$expected" ]; then
        echo "ok    $name"
    else
        echo "FAIL  $name (exit $code, expected $expected)"
        sed 's/^/        /' "$WORK/out.txt"
        FAILED=1
    fi
}

SAMPLE="$ROOT/sample"
DB="$WORK/p.exactly"
CAT="$WORK/catalog.db"
cp "$SAMPLE"/hr_2024-0[12].xlsx "$SAMPLE/hr.definition.json" "$WORK/"
touch -d '1 hour ago' "$WORK"/hr_2024-0[12].xlsx

step "version"            0 "$EXE" --version
step "define"             0 "$EXE" define "$WORK/hr_2024-01.xlsx" --output "$WORK/suggested.json"
step "snapshot 1"         0 "$EXE" snapshot "$WORK/hr_2024-01.xlsx" --definition "$WORK/hr.definition.json" --db "$DB"
step "snapshot 2"         0 "$EXE" snapshot "$WORK/hr_2024-02.xlsx" --definition "$WORK/hr.definition.json" --db "$DB"
step "snapshot repeat"    2 "$EXE" snapshot "$WORK/hr_2024-02.xlsx" --definition "$WORK/hr.definition.json" --db "$DB"
step "log"                0 "$EXE" log --db "$DB"
step "diff differences"   1 "$EXE" diff 1 2 --db "$DB" --exit-code
step "diff html"          0 "$EXE" diff 1 2 --db "$DB" --output "$WORK/report.html"
step "export-definition"  0 "$EXE" export-definition "$WORK/exported.json" --db "$DB"
step "compact"            0 "$EXE" compact --db "$DB"
step "catalog add"        0 "$EXE" catalog add "$WORK/hr_2024-01.xlsx" --project "$WORK/c.exactly" --definition "$WORK/hr.definition.json" --catalog "$CAT"
step "update"             0 "$EXE" update --all --catalog "$CAT"
step "update again"       0 "$EXE" update --all --catalog "$CAT"
step "compare"            0 "$EXE" compare --all --output-dir "$WORK/reports" --catalog "$CAT"
step "locked project"     5 sh -c "echo '{\"pid\":1,\"host\":\"other\"}' > '$DB.lock'; '$EXE' compact --db '$DB'"

[ -s "$WORK/report.html" ] || { echo "FAIL  report.html is empty"; FAILED=1; }
if [ "$FAILED" -eq 0 ]; then echo "All smoke tests passed."; else echo "Smoke test FAILED."; fi
exit "$FAILED"
