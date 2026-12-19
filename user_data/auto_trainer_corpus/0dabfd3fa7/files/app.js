const STORAGE_KEY = "methyl_todo_tasks_v1";

let state = {
  tasks: loadTasks(),
  filter: "all"
};

const form = document.getElementById("task-form");
const input = document.getElementById("task-input");
const list = document.getElementById("task-list");
const filterButtons = document.querySelectorAll(".filter-btn");
const remainingCount = document.getElementById("remaining-count");
const clearCompletedBtn = document.getElementById("clear-completed");

function loadTasks() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveTasks() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state.tasks));
}

function addTask(title) {
  const cleanTitle = title.trim();
  if (!cleanTitle) return;
  state.tasks.unshift({
    id: crypto.randomUUID(),
    title: cleanTitle,
    completed: false
  });
  saveTasks();
  render();
}

function toggleTask(id) {
  state.tasks = state.tasks.map((t) =>
    t.id === id ? { ...t, completed: !t.completed } : t
  );
  saveTasks();
  render();
}

function deleteTask(id) {
  state.tasks = state.tasks.filter((t) => t.id !== id);
  saveTasks();
  render();
}

function updateTaskTitle(id, newTitle) {
  const clean = newTitle.trim();
  if (!clean) {
    deleteTask(id);
    return;
  }
  state.tasks = state.tasks.map((t) =>
    t.id === id ? { ...t, title: clean } : t
  );
  saveTasks();
  render();
}

function clearCompleted() {
  state.tasks = state.tasks.filter((t) => !t.completed);
  saveTasks();
  render();
}

function getFilteredTasks() {
  if (state.filter === "active") {
    return state.tasks.filter((t) => !t.completed);
  }
  if (state.filter === "completed") {
    return state.tasks.filter((t) => t.completed);
  }
  return state.tasks;
}

function startInlineEdit(task, titleEl, itemEl) {
  const editInput = document.createElement("input");
  editInput.type = "text";
  editInput.className = "edit-input";
  editInput.value = task.title;

  let committed = false;
  const commit = () => {
    if (committed) return;
    committed = true;
    updateTaskTitle(task.id, editInput.value);
  };

  editInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      commit();
    } else if (e.key === "Escape") {
      committed = true;
      render();
    }
  });

  editInput.addEventListener("blur", commit);

  titleEl.replaceWith(editInput);
  editInput.focus();
  editInput.select();
}

function render() {
  const visibleTasks = getFilteredTasks();
  list.innerHTML = "";

  visibleTasks.forEach((task) => {
    const li = document.createElement("li");
    li.className = `task-item ${task.completed ? "completed" : ""}`;

    const mainDiv = document.createElement("div");
    mainDiv.className = "task-main";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = task.completed;
    checkbox.setAttribute("aria-label", `Marcar ${task.title} como completada`);
    checkbox.addEventListener("change", () => toggleTask(task.id));

    const span = document.createElement("span");
    span.className = "task-title";
    span.textContent = task.title;
    span.title = "Doble clic para editar";
    span.addEventListener("dblclick", () => startInlineEdit(task, span, li));

    mainDiv.append(checkbox, span);

    const actions = document.createElement("div");
    actions.className = "task-actions";

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn-edit";
    editBtn.textContent = "Editar";
    editBtn.addEventListener("click", () => startInlineEdit(task, span, li));

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn-delete";
    delBtn.textContent = "Eliminar";
    delBtn.addEventListener("click", () => deleteTask(task.id));

    actions.append(editBtn, delBtn);
    li.append(mainDiv, actions);
    list.appendChild(li);
  });

  const activeCount = state.tasks.filter((t) => !t.completed).length;
  remainingCount.textContent =
    activeCount === 1 ? "1 tarea pendiente" : `${activeCount} tareas pendientes`;

  filterButtons.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.filter === state.filter);
  });
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  addTask(input.value);
  input.value = "";
  input.focus();
});

filterButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    state.filter = btn.dataset.filter;
    render();
  });
});

clearCompletedBtn.addEventListener("click", clearCompleted);

render();
