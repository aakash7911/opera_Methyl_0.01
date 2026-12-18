class TaskStore {
  constructor() {
    this.tasks = new Map();
    this.nextId = 1;
  }

  create(title) {
    if (!title || typeof title !== "string" || !title.trim()) {
      throw new Error("El título de la tarea es obligatorio");
    }
    const task = {
      id: this.nextId++,
      title: title.trim(),
      completed: false,
      createdAt: new Date().toISOString()
    };
    this.tasks.set(task.id, task);
    return task;
  }

  list() {
    return Array.from(this.tasks.values());
  }

  toggle(id) {
    const task = this.tasks.get(Number(id));
    if (!task) return null;
    task.completed = !task.completed;
    return task;
  }

  remove(id) {
    return this.tasks.delete(Number(id));
  }
}

module.exports = { TaskStore };
