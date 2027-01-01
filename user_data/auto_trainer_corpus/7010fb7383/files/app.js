const STORAGE_KEY = "methyl_gastos_v1";

const form = document.getElementById("expense-form");
const descInput = document.getElementById("desc");
const amountInput = document.getElementById("amount");
const categoryInput = document.getElementById("category");
const filterSelect = document.getElementById("filter-category");
const clearAllBtn = document.getElementById("clear-all");
const listEl = document.getElementById("expense-list");
const emptyEl = document.getElementById("empty-state");
const totalEl = document.getElementById("total-display");

let expenses = loadExpenses();

function loadExpenses() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveExpenses() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(expenses));
}

function formatMoney(value) {
  return new Intl.NumberFormat("es-MX", {
    style: "currency",
    currency: "USD"
  }).format(value);
}

function render() {
  const selected = filterSelect.value;
  const visible = selected === "Todas"
    ? expenses
    : expenses.filter((item) => item.category === selected);

  listEl.innerHTML = "";
  emptyEl.style.display = visible.length === 0 ? "block" : "none";

  let sum = 0;
  for (const item of visible) {
    sum += item.amount;
    const li = document.createElement("li");
    li.className = "expense-item";

    const left = document.createElement("div");
    const title = document.createElement("div");
    title.textContent = item.desc;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${item.category} - ${item.date}`;
    left.append(title, meta);

    const right = document.createElement("div");
    right.className = "right";
    const amountSpan = document.createElement("span");
    amountSpan.textContent = formatMoney(item.amount);

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "delete-btn";
    delBtn.textContent = "Eliminar";
    delBtn.addEventListener("click", () => {
      expenses = expenses.filter((e) => e.id !== item.id);
      saveExpenses();
      render();
    });

    right.append(amountSpan, delBtn);
    li.append(left, right);
    listEl.appendChild(li);
  }

  totalEl.textContent = `Total: ${formatMoney(sum)}`;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const desc = descInput.value.trim();
  const amount = Number.parseFloat(amountInput.value);
  const category = categoryInput.value;

  if (!desc || Number.isNaN(amount) || amount <= 0) {
    return;
  }

  expenses.unshift({
    id: crypto.randomUUID(),
    desc,
    amount,
    category,
    date: new Date().toLocaleDateString("es-ES")
  });

  saveExpenses();
  render();
  form.reset();
  descInput.focus();
});

filterSelect.addEventListener("change", render);

clearAllBtn.addEventListener("click", () => {
  expenses = [];
  saveExpenses();
  render();
});

render();
