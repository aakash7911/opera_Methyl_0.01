import csv
from pathlib import Path
from uuid import uuid4

from expense_tracker.models import Expense

FIELDNAMES = ["expense_id", "date", "category", "amount", "note"]

class CsvExpenseStore:
    def __init__(self, csv_path: Path) -> None:
        self.csv_path = csv_path

    def ensure_file(self) -> None:
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.csv_path.exists():
            with self.csv_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
                writer.writeheader()

    def add_expense(self, date: str, category: str, amount: float, note: str = "") -> Expense:
        self.ensure_file()
        expense = Expense(
            expense_id=uuid4().hex[:8],
            date=date,
            category=category,
            amount=amount,
            note=note,
        )
        # Validate fields and date format before writing.
        Expense.from_row(expense.to_row())
        with self.csv_path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
            writer.writerow(expense.to_row())
        return expense

    def list_expenses(self) -> list[Expense]:
        self.ensure_file()
        items: list[Expense] = []
        with self.csv_path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                if row and any(v.strip() for v in row.values() if v):
                    items.append(Expense.from_row(row))
        return items
