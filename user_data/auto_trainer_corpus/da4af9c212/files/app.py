from flask import Flask, render_template, request, redirect, url_for
import json
import os

app = Flask(__name__)
DATA_FILE = "transactions.json"

def load_transactions():
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []

def save_transactions(transactions):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(transactions, f, ensure_ascii=False, indent=2)

@app.route("/", methods=["GET", "POST"])
def index():
    transactions = load_transactions()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        tx_type = request.form.get("tx_type", "expense").strip()
        amount_raw = request.form.get("amount", "0").strip()
        try:
            amount = float(amount_raw)
        except ValueError:
            amount = 0.0

        if title and amount > 0:
            transactions.append({
                "title": title,
                "type": "income" if tx_type == "income" else "expense",
                "amount": amount,
            })
            save_transactions(transactions)
        return redirect(url_for("index"))

    total_income = sum(t["amount"] for t in transactions if t["type"] == "income")
    total_expense = sum(t["amount"] for t in transactions if t["type"] == "expense")
    balance = total_income - total_expense

    return render_template(
        "index.html",
        transactions=transactions,
        total_income=total_income,
        total_expense=total_expense,
        balance=balance,
    )

@app.route("/delete/<int:idx>", methods=["POST"])
def delete_transaction(idx):
    transactions = load_transactions()
    if 0 <= idx < len(transactions):
        transactions.pop(idx)
        save_transactions(transactions)
    return redirect(url_for("index"))

if __name__ == "__main__":
    app.run(debug=True)
