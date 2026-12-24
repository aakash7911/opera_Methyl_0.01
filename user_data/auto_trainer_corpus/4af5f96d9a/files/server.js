const http = require("http");
const crypto = require("crypto");

// Demo user: password "SecretPassword123!" hashed with scrypt
const salt = crypto.randomBytes(16).toString("hex");
const passwordHash = crypto.scryptSync("SecretPassword123!", salt, 64).toString("hex");

const users = new Map([
  ["user@example.com", { id: "u_101", email: "user@example.com", salt, passwordHash }]
]);

// Server-side session store: sessionId -> { userId, expiresAt }
const sessions = new Map();

function parseCookies(req) {
  const header = req.headers.cookie || "";
  return Object.fromEntries(
    header
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const idx = part.indexOf("=");
        return idx === -1 ? [part, ""] : [part.slice(0, idx), decodeURIComponent(part.slice(idx + 1))];
      })
  );
}

function verifyPassword(plainPassword, user) {
  const derived = crypto.scryptSync(plainPassword, user.salt, 64);
  const stored = Buffer.from(user.passwordHash, "hex");
  if (derived.length !== stored.length) return false;
  return crypto.timingSafeEqual(derived, stored);
}

function getAuthenticatedSession(req) {
  const cookies = parseCookies(req);
  const sessionId = cookies.sid;
  if (!sessionId) return null;

  const session = sessions.get(sessionId);
  if (!session) return null;

  if (Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return null;
  }

  return session;
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 1e6) {
        reject(new Error("Payload too large"));
        req.destroy();
      }
    });
    req.on("end", () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch (err) {
        reject(err);
      }
    });
    req.on("error", reject);
  });
}

const server = http.createServer(async (req, res) => {
  if (req.method === "POST" && req.url === "/login") {
    try {
      const { email, password } = await readJsonBody(req);
      const user = users.get(String(email || "").toLowerCase());

      if (!user || !verifyPassword(String(password || ""), user)) {
        res.writeHead(401, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "Invalid credentials" }));
        return;
      }

      const sessionId = crypto.randomBytes(32).toString("hex");
      const ttlMs = 60 * 60 * 1000; // 1 hour
      sessions.set(sessionId, { userId: user.id, expiresAt: Date.now() + ttlMs });

      // Note: Add "; Secure" when serving over HTTPS in production
      res.writeHead(200, {
        "Content-Type": "application/json",
        "Set-Cookie": `sid=${sessionId}; HttpOnly; SameSite=Lax; Path=/; Max-Age=3600`
      });
      res.end(JSON.stringify({ message: "Logged in", userId: user.id }));
    } catch {
      res.writeHead(400, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: "Bad request" }));
    }
    return;
  }

  if (req.method === "GET" && req.url === "/profile") {
    const session = getAuthenticatedSession(req);
    if (!session) {
      res.writeHead(401, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: "Unauthorized or session expired" }));
      return;
    }

    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ userId: session.userId, sessionExpiresAt: session.expiresAt }));
    return;
  }

  if (req.method === "POST" && req.url === "/logout") {
    const cookies = parseCookies(req);
    if (cookies.sid) {
      sessions.delete(cookies.sid);
    }
    res.writeHead(200, {
      "Content-Type": "application/json",
      "Set-Cookie": "sid=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
    });
    res.end(JSON.stringify({ message: "Logged out" }));
    return;
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ error: "Not found" }));
});

server.listen(3000, () => {
  console.log("Auth server running on http://localhost:3000");
});
