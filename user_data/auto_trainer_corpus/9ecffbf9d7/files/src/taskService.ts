import { Task } from "./types.js";
import { loadTasks, saveTasks } from "./storage.js";

export function addTask(title: string, dueDate: string): Task {
  const tasks = loadTasks();
  const nextId = tasks.length > 0 ? Math.max(...tasks.map((t) => t.id)) + 1 : 1;
  const newTask: Task = {
    id: nextId,
    title,
    dueDate,
    completed: false,
  };
  tasks.push(newTask);
  saveTasks(tasks);
  return newTask;
}

export function listTasks(): Task[] {
  return loadTasks();
}

export function toggleTask(id: number): Task | null {
  const tasks = loadTasks();
  const target = tasks.find((t) => t.id === id);
  if (!target) {
    return null;
  }
  target.completed = !target.completed;
  saveTasks(tasks);
  return target;
}

export function getOverdueTasks(referenceDate = new Date()): Task[] {
  const todayStr = referenceDate.toISOString().slice(0, 10);
  return loadTasks().filter((t) => !t.completed && t.dueDate < todayStr);
}
