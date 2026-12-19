from dataclasses import dataclass
from datetime import datetime

@dataclass(frozen=True)
class Expense:
    expense_id: str
    date: str
    category: str
    amount: float
    note: str = ""

    def to_row(self) -> dict[str, str]:
        return {
            "expense_id": self.expense_id,
            "date": self.date,
            "category": self.category.strip().lower(),
            "amount": f"{self.amount:.2f}",
            "note": self.note.strip(),
        }

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "Expense":
        datetime.strptime(row["date"], "%Y-%m-%d")
        amount = float(row["amount"])
        if amount <= 0:
            raise ValueError("Amount must be greater than zero.")
        category = row["category"].strip().lower()
        if not category:
            raise ValueError("Category cannot be empty.")
        return cls(
            expense_id=row["expense_id"].strip(),
            date=row["date"].strip(),
            category=category,
            amount=amount,
            note=row.get("note", "").strip(),
        )
