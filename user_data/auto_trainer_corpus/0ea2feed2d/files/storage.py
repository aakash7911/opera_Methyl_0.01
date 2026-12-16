import json
from pathlib import Path
from typing import Any, Dict, List

DATA_FILE = Path("budget_data.json")

def load_entries() -> List[Dict[str, Any]]:
    if not DATA_FILE.exists():
        return []
    try:
        with DATA_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []

def save_entries(entries: List[Dict[str, Any]]) -> None:
    with DATA_FILE.open("w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)

def add_entry(entry_type: str, amount: float, note: str) -> Dict[str, Any]:
    entries = load_entries()
    entry = {
        "id": len(entries) + 1,
        "type": entry_type,
        "amount": round(float(amount), 2),
        "note": note.strip(),
    }
    entries.append(entry)
    save_entries(entries)
    return entry

def calculate_summary(entries: List[Dict[str, Any]]) -> Dict[str, float]:
    total_income = sum(e["amount"] for e in entries if e.get("type") == "income")
    total_expense = sum(e["amount"] for e in entries if e.get("type") == "expense")
    balance = round(total_income - total_expense, 2)
    return {
        "income": round(total_income, 2),
        "expense": round(total_expense, 2),
        "balance": balance,
    }
