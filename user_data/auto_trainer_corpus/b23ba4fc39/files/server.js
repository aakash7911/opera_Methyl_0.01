const http = require("http");
const crypto = require("crypto");

const users = new Map([["user@example.com", "secret123"]]);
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
    let data = "";
    req.on("data", (chunk) => {
      data += chunk;
      if (data.length > 1e6) reject(new Error("Payload too large"));
    });
    req.on("end", () => {
      try {
        resolve(data ? JSON.parse(data) : {});
      } catch (err) {
        reject(err);
      }
    });
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://localhost:3000");

  if (req.method === "POST" && url.pathname === "/login") {
    try {
      const { email, password } = await readJsonBody(req);
      const expectedPassword = users.get(email);
      if (!expectedPassword || expectedPassword !== password) {
        res.writeHead(401, { "Content-Type": "application/json" });
        return res.end(JSON.stringify({ error: "Invalid credentials" }));
      }

      const sessionId = crypto.randomBytes(32).toString("hex");
      sessions.set(sessionId, {
        email,
        expiresAt: Date.now() + 1000 * 60 * 60,
      });

      res.writeHead(200, {
        "Content-Type": "application/json",
        "Set-Cookie": `sid=${sessionId}; HttpOnly; SameSite=Lax; Path=/; Max-Age=3600`,
      });
      return res.end(JSON.stringify({ message: "Logged in" }));
    } catch {
      res.writeHead(400, { "Content-Type": "application/json" });
      return res.end(JSON.stringify({ error: "Bad request" }));
    }
  }

  if (req.method === "GET" && url.pathname === "/profile") {
    const cookies = parseCookies(req.headers.cookie);
    const session = sessions.get(cookies.sid);

    if (!session || session.expiresAt < Date.now()) {
      if (cookies.sid) sessions.delete(cookies.sid);
      res.writeHead(401, { "Content-Type": "application/json" });
      return res.end(JSON.stringify({ error: "Session invalid or expired" }));
    }

    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify({ user: session.email, verified: true }));
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ error: "Not found" }));
});

server.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
