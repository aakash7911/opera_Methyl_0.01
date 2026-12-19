from pathlib import Path
import pytest

from expense_tracker.analytics import budget_status, category_totals, filter_by_month
from expense_tracker.cli import main
from expense_tracker.storage import CsvExpenseStore

def test_add_list_and_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_file = tmp_path / "expenses.csv"
    store = CsvExpenseStore(db_file)

    store.add_expense("2026-12-01", "Groceries", 450.50, "Sabzi and atta")
    store.add_expense("2026-12-05", "groceries", 249.50, "Doodh")
    store.add_expense("2026-12-10", "Travel", 300.00, "Metro card")
    store.add_expense("2026-11-20", "Travel", 900.00, "Old month")

    dec_items = filter_by_month(store.list_expenses(), "2026-12")
    assert len(dec_items) == 3

    totals = category_totals(dec_items)
    assert totals == {"groceries": 700.00, "travel": 300.00}

    status = budget_status(dec_items, 1200.00)
    assert status == {
        "budget": 1200.00,
        "spent": 1000.00,
        "remaining": 200.00,
        "over_budget": False,
    }

    rc = main(["--db", str(db_file), "report", "--month", "2026-12", "--budget", "900"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "Over budget: True" in out

def test_invalid_amount_raises(tmp_path: Path) -> None:
    store = CsvExpenseStore(tmp_path / "expenses.csv")
    with pytest.raises(ValueError):
        store.add_expense("2026-12-12", "Food", -50.0, "Invalid")
