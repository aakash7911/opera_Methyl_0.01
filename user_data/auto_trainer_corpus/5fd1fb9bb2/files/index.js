const { addExpense, getSummary, listExpenses } = require("./tracker");

function runDemo() {
  addExpense("Groceries", 450, "Food");
  addExpense("Metro Card", 200, "Travel");
  addExpense("Notebook", 120, "Study");

  console.log("All Expenses:", listExpenses());
  console.log("Summary:", getSummary());
}

runDemo();
