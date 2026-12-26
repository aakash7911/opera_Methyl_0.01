const express = require("express");
const { runAsync, getAsync, allAsync } = require("../db");
const { validateCreateTask, validateUpdateTask } = require("../middleware/validateTask");

const router = express.Router();

function formatTask(row) {
  return {
    id: row.id,
    title: row.title,
    description: row.description,
    completed: Boolean(row.completed),
    created_at: row.created_at
  };
}

router.get("/", async (req, res, next) => {
  try {
    const rows = await allAsync("SELECT id, title, description, completed, created_at FROM tasks ORDER BY id DESC");
    res.json({ tasks: rows.map(formatTask) });
  } catch (err) {
    next(err);
  }
});

router.get("/:id", async (req, res, next) => {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: "El 'id' debe ser un número entero positivo." });
    }

    const row = await getAsync("SELECT id, title, description, completed, created_at FROM tasks WHERE id = ?", [id]);
    if (!row) {
      return res.status(404).json({ error: "Tarea no encontrada." });
    }

    res.json({ task: formatTask(row) });
  } catch (err) {
    next(err);
  }
});

router.post("/", validateCreateTask, async (req, res, next) => {
  try {
    const { title, description, completed } = req.validatedTask;
    const result = await runAsync(
      "INSERT INTO tasks (title, description, completed) VALUES (?, ?, ?)",
      [title, description, completed]
    );

    const created = await getAsync(
      "SELECT id, title, description, completed, created_at FROM tasks WHERE id = ?",
      [result.lastID]
    );

    res.status(201).json({ task: formatTask(created) });
  } catch (err) {
    next(err);
  }
});

router.put("/:id", validateUpdateTask, async (req, res, next) => {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: "El 'id' debe ser un número entero positivo." });
    }

    const existing = await getAsync("SELECT id FROM tasks WHERE id = ?", [id]);
    if (!existing) {
      return res.status(404).json({ error: "Tarea no encontrada." });
    }

    const fields = [];
    const values = [];

    for (const [key, val] of Object.entries(req.validatedUpdates)) {
      fields.push(`${key} = ?`);
      values.push(val);
    }

    values.push(id);
    await runAsync(`UPDATE tasks SET ${fields.join(", ")} WHERE id = ?`, values);

    const updated = await getAsync(
      "SELECT id, title, description, completed, created_at FROM tasks WHERE id = ?",
      [id]
    );

    res.json({ task: formatTask(updated) });
  } catch (err) {
    next(err);
  }
});

router.delete("/:id", async (req, res, next) => {
  try {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: "El 'id' debe ser un número entero positivo." });
    }

    const result = await runAsync("DELETE FROM tasks WHERE id = ?", [id]);
    if (result.changes === 0) {
      return res.status(404).json({ error: "Tarea no encontrada." });
    }

    res.status(200).json({ deleted: true, id });
  } catch (err) {
    next(err);
  }
});

module.exports = router;
