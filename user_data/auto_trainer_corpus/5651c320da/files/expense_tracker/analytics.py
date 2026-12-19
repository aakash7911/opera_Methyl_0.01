from collections import defaultdict
from expense_tracker.models import Expense

def filter_by_month(expenses: list[Expense], year_month: str) -> list[Expense]:
    if len(year_month) != 7 or year_month[4] != "-":
        raise ValueError("Month must be in YYYY-MM format.")
    return [item for item in expenses if item.date.startswith(year_month)]

def category_totals(expenses: list[Expense]) -> dict[str, float]:
    totals: dict[str, float] = defaultdict(float)
    for item in expenses:
        totals[item.category] += item.amount
    return {k: round(v, 2) for k, v in sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))}

def budget_status(expenses: list[Expense], monthly_budget: float) -> dict[str, float | bool]:
    if monthly_budget <= 0:
        raise ValueError("Monthly budget must be greater than zero.")
    spent = round(sum(item.amount for item in expenses), 2)
    remaining = round(monthly_budget - spent, 2)
    return {
        "budget": round(monthly_budget, 2),
        "spent": spent,
        "remaining": remaining,
        "over_budget": spent > monthly_budget,
    }
