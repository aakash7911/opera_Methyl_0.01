#!/usr/bin/env bash
set -euo pipefail

TMP_DB="/tmp/methyl_demo_expenses.csv"
rm -f "$TMP_DB"

python3 -m expense_tracker.cli --db "$TMP_DB" add --amount 650 --category food --date 2026-12-19 --note "Lunch"
python3 -m expense_tracker.cli --db "$TMP_DB" add --amount 1200 --category rent --date 2026-12-02 --note "Room share"
python3 -m expense_tracker.cli --db "$TMP_DB" report --month 2026-12 --budget 2500
pytest -q
