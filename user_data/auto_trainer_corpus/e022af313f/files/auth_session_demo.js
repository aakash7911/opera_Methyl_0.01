const crypto = require("crypto");
const http = require("http");

const sessions = new Map();

function createSession(userId) {
  const sessionId = crypto.randomBytes(32).toString("hex");
  sessions.set(sessionId, {
    userId,
    expiresAt: Date.now() + 1000 * 60 * 30
  });
  return sessionId;
}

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

function getVerifiedSession(req) {
  const cookies = parseCookies(req.headers.cookie);
  const sessionId = cookies.sid;
  if (!sessionId || !sessions.has(sessionId)) return null;

  const session = sessions.get(sessionId);
  if (Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return null;
  }
  return { sessionId, ...session };
}

const server = http.createServer((req, res) => {
  if (req.method === "POST" && req.url === "/login") {
    const sessionId = createSession("user_101");
    res.writeHead(200, {
      "Content-Type": "application/json",
      "Set-Cookie": `sid=${sessionId}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=1800`
    });
    res.end(JSON.stringify({ ok: true, message: "Logged in" }));
    return;
  }

  if (req.method === "GET" && req.url === "/profile") {
    const session = getVerifiedSession(req);
    if (!session) {
      res.writeHead(401, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: false, error: "Unauthorized" }));
      return;
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ok: true, userId: session.userId }));
    return;
  }

  if (req.method === "POST" && req.url === "/logout") {
    const session = getVerifiedSession(req);
    if (session) sessions.delete(session.sessionId);
    res.writeHead(200, {
      "Content-Type": "application/json",
      "Set-Cookie": "sid=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0"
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
