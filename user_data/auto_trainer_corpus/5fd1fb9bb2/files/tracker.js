const { loadExpenses, saveExpenses } = require("./storage");

function addExpense(title, amount, category = "General") {
  if (!title || typeof amount !== "number" || Number.isNaN(amount) || amount <= 0) {
    throw new Error("Valid title and positive numeric amount are required.");
  }
  const expenses = loadExpenses();
  const entry = {
    id: Date.now().toString(),
    title: title.trim(),
    amount: Number(amount.toFixed(2)),
    category: category.trim(),
    createdAt: new Date().toISOString()
  };
  expenses.push(entry);
  saveExpenses(expenses);
  return entry;
}

function getSummary() {
  const expenses = loadExpenses();
  const total = expenses.reduce((sum, item) => sum + item.amount, 0);
  const byCategory = expenses.reduce((acc, item) => {
    acc[item.category] = Number(((acc[item.category] || 0) + item.amount).toFixed(2));
    return acc;
  }, {});
  return {
    count: expenses.length,
    total: Number(total.toFixed(2)),
    byCategory
  };
}

function listExpenses() {
  return loadExpenses();
}

module.exports = {
  addExpense,
  getSummary,
  listExpenses
};
