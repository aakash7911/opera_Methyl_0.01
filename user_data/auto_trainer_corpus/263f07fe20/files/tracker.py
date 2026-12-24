from datetime import datetime
from typing import Any, Dict, List
from storage import load_expenses, save_expenses

def add_expense(amount: float, category: str, note: str = "") -> Dict[str, Any]:
    if amount <= 0:
        raise ValueError("খরচের পরিমাণ শূন্যের চেয়ে বড় হতে হবে।")
    expenses = load_expenses()
    entry = {
        "id": len(expenses) + 1,
        "amount": round(float(amount), 2),
        "category": category.strip() or "সাধারণ",
        "note": note.strip(),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    expenses.append(entry)
    save_expenses(expenses)
    return entry

def list_expenses(category: str | None = None) -> List[Dict[str, Any]]:
    expenses = load_expenses()
    if category:
        target = category.strip().lower()
        return [e for e in expenses if str(e.get("category", "")).lower() == target]
    return expenses

def category_summary() -> Dict[str, float]:
    expenses = load_expenses()
    summary: Dict[str, float] = {}
    for item in expenses:
        cat = str(item.get("category", "সাধারণ"))
        summary[cat] = round(summary.get(cat, 0.0) + float(item.get("amount", 0.0)), 2)
    return summary
