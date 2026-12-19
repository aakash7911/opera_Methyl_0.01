const fs = require("fs");
const path = require("path");

const DATA_FILE = path.join(__dirname, "expenses.json");

function loadExpenses() {
  if (!fs.existsSync(DATA_FILE)) {
    fs.writeFileSync(DATA_FILE, JSON.stringify([], null, 2), "utf8");
  }
  const raw = fs.readFileSync(DATA_FILE, "utf8");
  return JSON.parse(raw);
}

function saveExpenses(expenses) {
  fs.writeFileSync(DATA_FILE, JSON.stringify(expenses, null, 2), "utf8");
}

module.exports = {
  loadExpenses,
  saveExpenses
};
