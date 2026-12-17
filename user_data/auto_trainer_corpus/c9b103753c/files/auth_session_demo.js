const http = require("http");
const crypto = require("crypto");

const users = new Map([
  ["akash@example.com", { id: "u1", password: "SecretPassword123" }]
]);

const sessions = new Map();

function parseCookies(cookieHeader = "") {
  return Object.fromEntries(
    cookieHeader
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const idx = part.indexOf("=");
        return [part.slice(0, idx), decodeURIComponent(part.slice(idx + 1))];
      })
  );
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 1e5) {
        reject(new Error("Payload too large"));
        req.destroy();
      }
    });
    req.on("end", () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch {
        reject(new Error("Invalid JSON"));
      }
    });
  });
}

const server = http.createServer(async (req, res) => {
  if (req.method === "POST" && req.url === "/login") {
    try {
      const { email, password } = await readJsonBody(req);
      const user = users.get(email);

      if (!user || user.password !== password) {
        res.writeHead(401, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: false, error: "Invalid credentials" }));
        return;
      }

      const sessionId = crypto.randomBytes(32).toString("hex");
      const expiresAt = Date.now() + 15 * 60 * 1000;
      sessions.set(sessionId, { userId: user.id, expiresAt });

      res.writeHead(200, {
        "Content-Type": "application/json",
        "Set-Cookie": `sid=${sessionId}; HttpOnly; Path=/; SameSite=Lax; Max-Age=900`
      });
      res.end(JSON.stringify({ ok: true, message: "Logged in" }));
    } catch (err) {
      res.writeHead(400, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: false, error: err.message }));
    }
    return;
  }

  if (req.method === "GET" && req.url === "/profile") {
    const cookies = parseCookies(req.headers.cookie);
    const session = cookies.sid ? sessions.get(cookies.sid) : null;

    if (!session || session.expiresAt < Date.now()) {
      if (cookies.sid) sessions.delete(cookies.sid);
      res.writeHead(401, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: false, error: "Session invalid or expired" }));
      return;
    }

    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ok: true, userId: session.userId, verified: true }));
    return;
  }

  if (req.method === "POST" && req.url === "/logout") {
    const cookies = parseCookies(req.headers.cookie);
    if (cookies.sid) sessions.delete(cookies.sid);
    res.writeHead(200, {
      "Content-Type": "application/json",
      "Set-Cookie": "sid=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0"
    });
    res.end(JSON.stringify({ ok: true, message: "Logged out" }));
    return;
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ ok: false, error: "Not found" }));
});

server.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
