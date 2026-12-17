const crypto = require("crypto");
const http = require("http");

const sessions = new Map();
const DEMO_USER = { id: "u_101", email: "user@example.com", password: "secret123" };

function parseCookies(req) {
  const header = req.headers.cookie || "";
  return Object.fromEntries(
    header
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const idx = part.indexOf("=");
        return [part.slice(0, idx), decodeURIComponent(part.slice(idx + 1))];
      })
  );
}

function getSession(req) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid) return null;
  const session = sessions.get(sid);
  if (!session) return null;
  if (Date.now() > session.expiresAt) {
    sessions.delete(sid);
    return null;
  }
  return session;
}

const server = http.createServer((req, res) => {
  if (req.method === "POST" && req.url === "/login") {
    let body = "";
    req.on("data", (chunk) => (body += chunk));
    req.on("end", () => {
      const { email, password } = JSON.parse(body || "{}");
      if (email !== DEMO_USER.email || password !== DEMO_USER.password) {
        res.writeHead(401, { "Content-Type": "application/json" });
        return res.end(JSON.stringify({ error: "Invalid credentials" }));
      }
      const sid = crypto.randomBytes(32).toString("hex");
      sessions.set(sid, {
        userId: DEMO_USER.id,
        expiresAt: Date.now() + 15 * 60 * 1000,
      });
      res.writeHead(200, {
        "Content-Type": "application/json",
        "Set-Cookie": `sid=${sid}; HttpOnly; Path=/; SameSite=Lax; Max-Age=900`,
      });
      res.end(JSON.stringify({ ok: true, message: "Logged in" }));
    });
    return;
  }

  if (req.method === "GET" && req.url === "/profile") {
    const session = getSession(req);
    if (!session) {
      res.writeHead(401, { "Content-Type": "application/json" });
      return res.end(JSON.stringify({ error: "Unauthorized or session expired" }));
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify({ userId: session.userId, authenticated: true }));
  }

  if (req.method === "POST" && req.url === "/logout") {
    const session = getSession(req);
    const cookies = parseCookies(req);
    if (session && cookies.sid) sessions.delete(cookies.sid);
    res.writeHead(200, {
      "Content-Type": "application/json",
      "Set-Cookie": "sid=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0",
    });
    return res.end(JSON.stringify({ ok: true, message: "Logged out" }));
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ error: "Not found" }));
});

server.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
