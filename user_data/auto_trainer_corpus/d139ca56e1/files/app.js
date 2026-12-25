const DURATIONS = {
  focus: 25 * 60,
  short: 5 * 60,
  long: 15 * 60
};

const STORAGE_KEYS = {
  tasks: "pomodoro_tasks_v1",
  theme: "pomodoro_theme_v1",
  completed: "pomodoro_completed_v1"
};

let currentMode = "focus";
let remainingSeconds = DURATIONS.focus;
let intervalId = null;
let completedFocusCount = Number(localStorage.getItem(STORAGE_KEYS.completed) || 0);
let tasks = JSON.parse(localStorage.getItem(STORAGE_KEYS.tasks) || "[]");

const timeDisplay = document.getElementById("timeDisplay");
const statusText = document.getElementById("statusText");
const startPauseBtn = document.getElementById("startPauseBtn");
const resetBtn = document.getElementById("resetBtn");
const soundTestBtn = document.getElementById("soundTestBtn");
const themeToggle = document.getElementById("themeToggle");
const completedCountEl = document.getElementById("completedCount");
const modeButtons = document.querySelectorAll(".mode-btn");
const taskForm = document.getElementById("taskForm");
const taskInput = document.getElementById("taskInput");
const taskList = document.getElementById("taskList");

function playChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    const notes = [523.25, 659.25, 783.99];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      const start = ctx.currentTime + idx * 0.16;
      gain.gain.setValueAtTime(0.001, start);
      gain.gain.exponentialRampToValueAtTime(0.18, start + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.45);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + 0.46);
    });
  } catch (err) {
    console.warn("Audio playback unavailable:", err);
  }
}

function formatTime(totalSec) {
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function renderTimer() {
  timeDisplay.textContent = formatTime(remainingSeconds);
  completedCountEl.textContent = String(completedFocusCount);
  document.title = `${formatTime(remainingSeconds)} - Pomodoro Focus`;
}

function stopTimer() {
  if (intervalId !== null) {
    clearInterval(intervalId);
    intervalId = null;
  }
  startPauseBtn.textContent = "Start";
}

function handleSessionComplete() {
  stopTimer();
  playChime();

  if (currentMode === "focus") {
    completedFocusCount += 1;
    localStorage.setItem(STORAGE_KEYS.completed, String(completedFocusCount));
    statusText.textContent = "Focus session finished! Take a break.";
    switchMode(completedFocusCount % 4 === 0 ? "long" : "short");
  } else {
    statusText.textContent = "Break over! Ready for the next focus block.";
    switchMode("focus");
  }
}

function startTimer() {
  if (intervalId !== null) return;
  startPauseBtn.textContent = "Pause";
  statusText.textContent =
    currentMode === "focus" ? "Focusing on your work..." : "Relaxing on break...";

  intervalId = setInterval(() => {
    remainingSeconds -= 1;
    renderTimer();
    if (remainingSeconds <= 0) {
      handleSessionComplete();
    }
  }, 1000);
}

function switchMode(mode) {
  stopTimer();
  currentMode = mode;
  remainingSeconds = DURATIONS[mode];

  modeButtons.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === mode);
  });

  statusText.textContent =
    mode === "focus" ? "Ready to focus" : "Ready for break";
  renderTimer();
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem(STORAGE_KEYS.theme, theme);
  themeToggle.textContent = theme === "dark" ? "Light Mode" : "Dark Mode";
}

function saveTasks() {
  localStorage.setItem(STORAGE_KEYS.tasks, JSON.stringify(tasks));
}

function renderTasks() {
  taskList.innerHTML = "";
  tasks.forEach((task) => {
    const li = document.createElement("li");
    li.className = `task-item${task.completed ? " completed" : ""}`;

    const left = document.createElement("div");
    left.className = "task-left";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = task.completed;
    checkbox.addEventListener("change", () => {
      task.completed = checkbox.checked;
      saveTasks();
      renderTasks();
    });

    const span = document.createElement("span");
    span.className = "task-title";
    span.textContent = task.title;

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "delete-btn";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", () => {
      tasks = tasks.filter((t) => t.id !== task.id);
      saveTasks();
      renderTasks();
    });

    left.appendChild(checkbox);
    left.appendChild(span);
    li.appendChild(left);
    li.appendChild(delBtn);
    taskList.appendChild(li);
  });
}

startPauseBtn.addEventListener("click", () => {
  if (intervalId !== null) {
    stopTimer();
    statusText.textContent = "Paused";
  } else {
    startTimer();
  }
});

resetBtn.addEventListener("click", () => {
  stopTimer();
  remainingSeconds = DURATIONS[currentMode];
  statusText.textContent = "Timer reset";
  renderTimer();
});

soundTestBtn.addEventListener("click", playChime);

themeToggle.addEventListener("click", () => {
  const current = document.documentElement.getAttribute("data-theme") || "light";
  applyTheme(current === "light" ? "dark" : "light");
});

modeButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    switchMode(btn.dataset.mode);
  });
});

taskForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const title = taskInput.value.trim();
  if (!title) return;
  tasks.unshift({
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    title,
    completed: false
  });
  taskInput.value = "";
  saveTasks();
  renderTasks();
});

const savedTheme = localStorage.getItem(STORAGE_KEYS.theme) || "light";
applyTheme(savedTheme);
renderTimer();
renderTasks();
