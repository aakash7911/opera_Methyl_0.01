import sqlite3
from pathlib import Path
from flask import Flask, jsonify, request

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tasks.db"

app = Flask(__name__)

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                completed INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.commit()

@app.get("/health")
def health():
    return jsonify({"status": "ok"}), 200

@app.get("/tasks")
def list_tasks():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, title, notes, completed FROM tasks ORDER BY id DESC"
        ).fetchall()
    tasks = [
        {
            "id": row["id"],
            "title": row["title"],
            "notes": row["notes"],
            "completed": bool(row["completed"]),
        }
        for row in rows
    ]
    return jsonify({"tasks": tasks}), 200

@app.post("/tasks")
def create_task():
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()
    notes = (payload.get("notes") or "").strip()
    if not title:
        return jsonify({"error": "El campo 'title' es obligatorio."}), 400

    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO tasks (title, notes, completed) VALUES (?, ?, 0)",
            (title, notes),
        )
        conn.commit()
        task_id = cursor.lastrowid

    return (
        jsonify(
            {
                "id": task_id,
                "title": title,
                "notes": notes,
                "completed": False,
            }
        ),
        201,
    )

@app.patch("/tasks/<int:task_id>")
def update_task(task_id: int):
    payload = request.get_json(silent=True) or {}
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, title, notes, completed FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            return jsonify({"error": "Tarea no encontrada."}), 404

        title = row["title"]
        notes = row["notes"]
        completed = bool(row["completed"])

        if "title" in payload:
            candidate = str(payload["title"] or "").strip()
            if not candidate:
                return jsonify({"error": "El campo 'title' no puede estar vacío."}), 400
            title = candidate

        if "notes" in payload:
            notes = str(payload["notes"] or "").strip()

        if "completed" in payload:
            if not isinstance(payload["completed"], bool):
                return jsonify({"error": "El campo 'completed' debe ser booleano."}), 400
            completed = payload["completed"]

        conn.execute(
            "UPDATE tasks SET title = ?, notes = ?, completed = ? WHERE id = ?",
            (title, notes, int(completed), task_id),
        )
        conn.commit()

    return (
        jsonify(
            {
                "id": task_id,
                "title": title,
                "notes": notes,
                "completed": completed,
            }
        ),
        200,
    )

@app.delete("/tasks/<int:task_id>")
def delete_task(task_id: int):
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Tarea no encontrada."}), 404

    return jsonify({"deleted": True, "id": task_id}), 200

if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=True)
