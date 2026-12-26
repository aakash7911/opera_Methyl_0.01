function validateCreateTask(req, res, next) {
  const { title, description, completed } = req.body;

  if (typeof title !== "string" || title.trim().length === 0) {
    return res.status(400).json({
      error: "El campo 'title' es obligatorio y debe ser un texto no vacío."
    });
  }

  if (description !== undefined && typeof description !== "string") {
    return res.status(400).json({
      error: "El campo 'description' debe ser un texto."
    });
  }

  if (completed !== undefined && typeof completed !== "boolean") {
    return res.status(400).json({
      error: "El campo 'completed' debe ser un valor booleano (true o false)."
    });
  }

  req.validatedTask = {
    title: title.trim(),
    description: description !== undefined ? description.trim() : "",
    completed: completed !== undefined ? (completed ? 1 : 0) : 0
  };

  next();
}

function validateUpdateTask(req, res, next) {
  const { title, description, completed } = req.body;
  const updates = {};

  if (title !== undefined) {
    if (typeof title !== "string" || title.trim().length === 0) {
      return res.status(400).json({
        error: "Si envías 'title', debe ser un texto no vacío."
      });
    }
    updates.title = title.trim();
  }

  if (description !== undefined) {
    if (typeof description !== "string") {
      return res.status(400).json({
        error: "Si envías 'description', debe ser un texto."
      });
    }
    updates.description = description.trim();
  }

  if (completed !== undefined) {
    if (typeof completed !== "boolean") {
      return res.status(400).json({
        error: "Si envías 'completed', debe ser un valor booleano (true o false)."
      });
    }
    updates.completed = completed ? 1 : 0;
  }

  if (Object.keys(updates).length === 0) {
    return res.status(400).json({
      error: "Debes enviar al menos un campo válido para actualizar (title, description o completed)."
    });
  }

  req.validatedUpdates = updates;
  next();
}

module.exports = {
  validateCreateTask,
  validateUpdateTask
};
