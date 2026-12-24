from flask import Blueprint, current_app, jsonify, request
from app.service import create_task, delete_task, list_tasks, toggle_task

tasks_bp = Blueprint("tasks", __name__)

@tasks_bp.get("/health")
def health() -> tuple:
    return jsonify({"status": "ok"}), 200

@tasks_bp.get("/tasks")
def get_tasks() -> tuple:
    tasks = list_tasks(current_app.config["DATABASE_PATH"])
    return jsonify({"tasks": tasks}), 200

@tasks_bp.post("/tasks")
def post_task() -> tuple:
    payload = request.get_json(silent=True) or {}
    title = payload.get("title", "")
    if not isinstance(title, str):
        return jsonify({"error": "El campo 'title' debe ser texto."}), 400
    try:
        task = create_task(current_app.config["DATABASE_PATH"], title)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(task), 201

@tasks_bp.patch("/tasks/<int:task_id>/toggle")
def patch_toggle_task(task_id: int) -> tuple:
    task = toggle_task(current_app.config["DATABASE_PATH"], task_id)
    if task is None:
        return jsonify({"error": "Tarea no encontrada."}), 404
    return jsonify(task), 200

@tasks_bp.delete("/tasks/<int:task_id>")
def remove_task(task_id: int) -> tuple:
    deleted = delete_task(current_app.config["DATABASE_PATH"], task_id)
    if not deleted:
        return jsonify({"error": "Tarea no encontrada."}), 404
    return jsonify({"deleted": True, "id": task_id}), 200
