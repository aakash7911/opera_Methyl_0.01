import pytest
import app as task_app

@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_tasks.db"
    monkeypatch.setattr(task_app, "DB_PATH", db_file)
    task_app.init_db()
    task_app.app.config["TESTING"] = True
    with task_app.app.test_client() as test_client:
        yield test_client

def test_health_and_empty_tasks(client):
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.get_json() == {"status": "ok"}

    tasks_res = client.get("/tasks")
    assert tasks_res.status_code == 200
    assert tasks_res.get_json() == {"tasks": []}

def test_create_update_and_delete_task(client):
    create_res = client.post(
        "/tasks",
        json={"title": "Estudiar SQLite", "notes": "Revisar índices"},
    )
    assert create_res.status_code == 201
    created = create_res.get_json()
    task_id = created["id"]
    assert created["completed"] is False

    patch_res = client.patch(f"/tasks/{task_id}", json={"completed": True})
    assert patch_res.status_code == 200
    assert patch_res.get_json()["completed"] is True

    delete_res = client.delete(f"/tasks/{task_id}")
    assert delete_res.status_code == 200
    assert delete_res.get_json()["deleted"] is True

    missing_res = client.delete(f"/tasks/{task_id}")
    assert missing_res.status_code == 404

def test_validation_errors(client):
    bad_create = client.post("/tasks", json={"title": "   "})
    assert bad_create.status_code == 400

    bad_patch = client.post("/tasks", json={"title": "Tarea válida"})
    task_id = bad_patch.get_json()["id"]
    invalid_bool = client.patch(f"/tasks/{task_id}", json={"completed": "yes"})
    assert invalid_bool.status_code == 400
