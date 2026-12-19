import argparse
from datetime import date
from pathlib import Path
from typing import Sequence

from expense_tracker.analytics import budget_status, category_totals, filter_by_month
from expense_tracker.storage import CsvExpenseStore

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hinglish-ready CLI Expense Tracker")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("data/expenses.csv"),
        help="Path to CSV storage file",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add_p = sub.add_parser("add", help="Add a new expense")
    add_p.add_argument("--amount", type=float, required=True, help="Expense amount")
    add_p.add_argument("--category", type=str, required=True, help="Expense category")
    add_p.add_argument("--date", type=str, default=date.today().isoformat(), help="YYYY-MM-DD")
    add_p.add_argument("--note", type=str, default="", help="Optional note")

    report_p = sub.add_parser("report", help="Show monthly report and budget status")
    report_p.add_argument("--month", type=str, required=True, help="Target month in YYYY-MM format")
    report_p.add_argument("--budget", type=float, default=None, help="Optional monthly budget")

    return parser

def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = CsvExpenseStore(args.db)

    if args.command == "add":
        exp = store.add_expense(
            date=args.date,
            category=args.category,
            amount=args.amount,
            note=args.note,
        )
        print(f"Added [{exp.expense_id}] {exp.date} | {exp.category}: {exp.amount:.2f}")
        return 0

    if args.command == "report":
        all_items = store.list_expenses()
        monthly = filter_by_month(all_items, args.month)
        totals = category_totals(monthly)
        print(f"Report for {args.month} (items: {len(monthly)})")
        if not totals:
            print("  Koi kharch record nahi mila.")
        for cat, amt in totals.items():
            print(f"  - {cat}: {amt:.2f}")
        if args.budget is not None:
            status = budget_status(monthly, args.budget)
            print(
                f"Budget: {status['budget']:.2f} | Spent: {status['spent']:.2f} | "
                f"Remaining: {status['remaining']:.2f} | Over budget: {status['over_budget']}"
            )
        return 0

    return 1

if __name__ == "__main__":
    raise SystemExit(main())
