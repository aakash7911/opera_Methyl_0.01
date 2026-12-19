import fs from "node:fs";
import path from "node:path";
import { Task } from "./types.js";

const DATA_PATH = path.resolve(process.cwd(), "tasks.json");

export function loadTasks(): Task[] {
  if (!fs.existsSync(DATA_PATH)) {
    return [];
  }
  const raw = fs.readFileSync(DATA_PATH, "utf-8").trim();
  if (!raw) {
    return [];
  }
  return JSON.parse(raw) as Task[];
}

export function saveTasks(tasks: Task[]): void {
  fs.writeFileSync(DATA_PATH, JSON.stringify(tasks, null, 2), "utf-8");
}
