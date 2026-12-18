const { describe, it, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { createApp } = require("../src/server");

describe("API de tareas", () => {
  let server;
  let baseUrl;

  before(async () => {
    server = createApp();
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const { port } = server.address();
    baseUrl = `http://127.0.0.1:${port}`;
  });

  after(async () => {
    await new Promise((resolve) => server.close(resolve));
  });

  it("crea, lista, alterna y elimina una tarea", async () => {
    const createRes = await fetch(`${baseUrl}/tasks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: "Preparar despliegue" })
    });
    assert.equal(createRes.status, 201);
    const { task } = await createRes.json();
    assert.equal(task.title, "Preparar despliegue");
    assert.equal(task.completed, false);

    const listRes = await fetch(`${baseUrl}/tasks`);
    assert.equal(listRes.status, 200);
    const listData = await listRes.json();
    assert.equal(listData.tasks.length, 1);

    const toggleRes = await fetch(`${baseUrl}/tasks/${task.id}/toggle`, {
      method: "PATCH"
    });
    assert.equal(toggleRes.status, 200);
    const toggled = await toggleRes.json();
    assert.equal(toggled.task.completed, true);

    const deleteRes = await fetch(`${baseUrl}/tasks/${task.id}`, {
      method: "DELETE"
    });
    assert.equal(deleteRes.status, 200);
  });
});
