const http = require("node:http");
const { TaskStore } = require("./store");

function createApp(store = new TaskStore()) {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host || "localhost"}`);
    const parts = url.pathname.split("/").filter(Boolean);

    res.setHeader("Content-Type", "application/json; charset=utf-8");

    try {
      if (req.method === "GET" && url.pathname === "/health") {
        res.writeHead(200);
        res.end(JSON.stringify({ status: "ok" }));
        return;
      }

      if (req.method === "GET" && url.pathname === "/tasks") {
        res.writeHead(200);
        res.end(JSON.stringify({ tasks: store.list() }));
        return;
      }

      if (req.method === "POST" && url.pathname === "/tasks") {
        const body = await readJsonBody(req);
        const created = store.create(body.title);
        res.writeHead(201);
        res.end(JSON.stringify({ task: created }));
        return;
      }

      if (req.method === "PATCH" && parts.length === 3 && parts[0] === "tasks" && parts[2] === "toggle") {
        const updated = store.toggle(parts[1]);
        if (!updated) {
          res.writeHead(404);
          res.end(JSON.stringify({ error: "Tarea no encontrada" }));
          return;
        }
        res.writeHead(200);
        res.end(JSON.stringify({ task: updated }));
        return;
      }

      if (req.method === "DELETE" && parts.length === 2 && parts[0] === "tasks") {
        const deleted = store.remove(parts[1]);
        if (!deleted) {
          res.writeHead(404);
          res.end(JSON.stringify({ error: "Tarea no encontrada" }));
          return;
        }
        res.writeHead(200);
        res.end(JSON.stringify({ deleted: true }));
        return;
      }

      res.writeHead(404);
      res.end(JSON.stringify({ error: "Ruta no encontrada" }));
    } catch (err) {
      res.writeHead(400);
      res.end(JSON.stringify({ error: err.message }));
    }
  });
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 1e6) {
        reject(new Error("Cuerpo demasiado grande"));
        req.destroy();
      }
    });
    req.on("end", () => {
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        reject(new Error("JSON inválido"));
      }
    });
    req.on("error", reject);
  });
}

if (require.main === module) {
  const port = Number(process.env.PORT) || 3000;
  const server = createApp();
  server.listen(port, () => {
    console.log(`Servidor de tareas escuchando en http://localhost:${port}`);
  });
}

module.exports = { createApp };
