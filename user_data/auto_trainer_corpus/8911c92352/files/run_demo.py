from datetime import date, timedelta
from fastapi.testclient import TestClient
from app.main import app

def main() -> None:
    with TestClient(app) as client:
        created = client.post(
            "/tasks",
            json={
                "title": "Preparar documentación del API",
                "description": "Revisar endpoints y códigos de estado",
                "status": "en_progreso",
                "due_date": (date.today() + timedelta(days=3)).isoformat(),
            },
        )
        assert created.status_code == 201, created.text
        task = created.json()
        print("Creada:", task)

        fetched = client.get(f"/tasks/{task['id']}")
        assert fetched.status_code == 200
        print("Consultada:", fetched.json())

        updated = client.patch(
            f"/tasks/{task['id']}",
            json={"status": "completada"},
        )
        assert updated.status_code == 200
        print("Actualizada:", updated.json())

        all_tasks = client.get("/tasks").json()
        print("Total de tareas:", len(all_tasks))

if __name__ == "__main__":
    main()
