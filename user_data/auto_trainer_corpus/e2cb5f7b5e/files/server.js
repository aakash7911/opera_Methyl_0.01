const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

const sessions = new Map();

app.post("/login", (req, res) => {
  const { username, password } = req.body;
  if (!username || !password) {
    return res.status(400).json({ error: "Username and password required" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  sessions.set(sessionId, {
    username,
    expiresAt: Date.now() + 1000 * 60 * 60
  });

  res.setHeader(
    "Set-Cookie",
    `sid=${sessionId}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=3600`
  );
  return res.json({ message: "Logged in", user: username });
});

function requireSession(req, res, next) {
  const cookieHeader = req.headers.cookie || "";
  const match = cookieHeader.match(/(?:^|;\s*)sid=([a-f0-9]+)/);
  const sessionId = match ? match[1] : null;
  const session = sessionId ? sessions.get(sessionId) : null;

  if (!session || session.expiresAt < Date.now()) {
    if (sessionId) sessions.delete(sessionId);
    return res.status(401).json({ error: "Invalid or expired session" });
  }

  req.user = session.username;
  next();
}

app.get("/profile", requireSession, (req, res) => {
  return res.json({ user: req.user, verified: true });
});

app.post("/logout", requireSession, (req, res) => {
  const cookieHeader = req.headers.cookie || "";
  const match = cookieHeader.match(/(?:^|;\s*)sid=([a-f0-9]+)/);
  if (match) sessions.delete(match[1]);
  res.setHeader("Set-Cookie", "sid=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
