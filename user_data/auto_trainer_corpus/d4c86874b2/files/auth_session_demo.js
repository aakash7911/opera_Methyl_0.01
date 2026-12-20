const crypto = require("crypto");
const http = require("http");

const sessions = new Map();
const DEMO_USER = {
  id: "user_101",
  email: "dev@example.com",
  salt: "random_salt_123",
};
DEMO_USER.passwordHash = crypto
  .scryptSync("CorrectPass123!", DEMO_USER.salt, 64)
  .toString("hex");

function verifyPassword(password, user) {
  const derived = crypto.scryptSync(password, user.salt, 64);
  const stored = Buffer.from(user.passwordHash, "hex");
  return derived.length === stored.length && crypto.timingSafeEqual(derived, stored);
}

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

function getValidSession(req) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid || !sessions.has(sid)) return null;
  const session = sessions.get(sid);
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
      try {
        const { email, password } = JSON.parse(body || "{}");
        if (email !== DEMO_USER.email || !verifyPassword(password || "", DEMO_USER.passwordHash ? DEMO_USER : DEMO_USER)) {
          res.writeHead(401, { "Content-Type": "application/json" });
          res.end(JSON.stringify({ error: "Invalid credentials" }));
          return;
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
        res.end(JSON.stringify({ message: "Logged in" }));
      } catch {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "Bad request" }));
      }
    });
    return;
  }

  if (req.method === "GET" && req.url === "/profile") {
    const session = getValidSession(req);
    if (!session) {
      res.writeHead(401, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: "Unauthorized or expired session" }));
      return;
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ userId: session.userId, authenticated: true }));
    return;
  }

  if (req.method === "POST" && req.url === "/logout") {
    const cookies = parseCookies(req);
    if (cookies.sid) sessions.delete(cookies.sid);
    res.writeHead(200, {
      "Content-Type": "application/json",
      "Set-Cookie": "sid=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0",
    });
    res.end(JSON.stringify({ message: "Logged out" }));
    return;
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ error: "Not found" }));
});

server.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
