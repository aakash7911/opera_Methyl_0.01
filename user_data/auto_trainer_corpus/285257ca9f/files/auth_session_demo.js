const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

// Demo user with salted password hash (production mein database use karein)
const salt = crypto.randomBytes(16).toString("hex");
const demoUser = {
  id: "u_101",
  email: "user@example.com",
  salt,
  passwordHash: crypto.scryptSync("StrongPass123!", salt, 64).toString("hex"),
};

// Active sessions store: sessionId -> { userId, expiresAt }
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
        return [part.slice(0, idx), decodeURIComponent(part.slice(idx + 1))];
      })
  );
}

function verifyPassword(password, user) {
  const derived = crypto.scryptSync(password, user.salt, 64);
  const stored = Buffer.from(user.passwordHash, "hex");
  if (derived.length !== stored.length) return false;
  return crypto.timingSafeEqual(derived, stored);
}

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid || !sessions.has(sid)) {
    return res.status(401).json({ error: "Unauthorized: valid session required" });
  }

  const session = sessions.get(sid);
  if (Date.now() > session.expiresAt) {
    sessions.delete(sid);
    return res.status(401).json({ error: "Session expired" });
  }

  req.session = session;
  next();
}

app.post("/login", (req, res) => {
  const { email, password } = req.body || {};
  if (email !== demoUser.email || !password || !verifyPassword(password, demoUser)) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  const ttlMs = 1000 * 60 * 30; // 30 minutes
  sessions.set(sessionId, {
    userId: demoUser.id,
    expiresAt: Date.now() + ttlMs,
  });

  // Note: Production mein HTTPS ke saath "Secure" flag zaroor add karein
  res.setHeader(
    "Set-Cookie",
    `sid=${sessionId}; HttpOnly; SameSite=Lax; Path=/; Max-Age=1800`
  );
  return res.json({ message: "Logged in safely", userId: demoUser.id });
});

app.get("/profile", requireSession, (req, res) => {
  return res.json({
    userId: req.session.userId,
    expiresAt: new Date(req.session.expiresAt).toISOString(),
  });
});

app.post("/logout", requireSession, (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) sessions.delete(cookies.sid);
  res.setHeader("Set-Cookie", "sid=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
