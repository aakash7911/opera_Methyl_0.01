const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

const sessions = new Map();

function parseCookies(cookieHeader = "") {
  return Object.fromEntries(
    cookieHeader
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const idx = part.indexOf("=");
        return idx === -1 ? [part, ""] : [part.slice(0, idx), decodeURIComponent(part.slice(idx + 1))];
      })
  );
}

function createSession(userId) {
  const sessionId = crypto.randomBytes(32).toString("hex");
  const now = Date.now();
  sessions.set(sessionId, {
    userId,
    createdAt: now,
    expiresAt: now + 1000 * 60 * 60,
  });
  return sessionId;
}

function requireAuth(req, res, next) {
  const cookies = parseCookies(req.headers.cookie);
  const sessionId = cookies.sid;
  if (!sessionId) {
    return res.status(401).json({ error: "Unauthorized" });
  }

  const session = sessions.get(sessionId);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return res.status(401).json({ error: "Session expired or invalid" });
  }

  req.user = { id: session.userId, sessionId };
  next();
}

app.post("/login", (req, res) => {
  const { username, password } = req.body || {};
  // Demo check: real app mein hashed password aur MFA verify karein
  if (!username || password !== "correct-password-demo") {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sessionId = createSession(username);
  res.setHeader(
    "Set-Cookie",
    `sid=${sessionId}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=3600`
  );
  return res.json({ message: "Logged in", user: username });
});

app.get("/profile", requireAuth, (req, res) => {
  return res.json({ userId: req.user.id, verified: true });
});

app.post("/logout", requireAuth, (req, res) => {
  sessions.delete(req.user.sessionId);
  res.setHeader("Set-Cookie", "sid=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
