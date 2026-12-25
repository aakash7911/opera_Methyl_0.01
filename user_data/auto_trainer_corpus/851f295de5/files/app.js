const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

// Demo user store (in production, use a real database and hash passwords with Argon2/bcrypt)
const users = new Map([
  [
    "alice@example.com",
    {
      id: "usr_101",
      email: "alice@example.com",
      passwordHash: hashPassword("CorrectHorseBatteryStaple123!")
    }
  ]
]);

// Server-side session store (in production, use Redis or a database)
const sessions = new Map();

function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString("hex");
  const derived = crypto.scryptSync(password, salt, 64).toString("hex");
  return `${salt}:${derived}`;
}

function verifyPassword(password, storedHash) {
  const [salt, keyHex] = storedHash.split(":");
  const keyBuffer = Buffer.from(keyHex, "hex");
  const derivedBuffer = crypto.scryptSync(password, salt, 64);
  if (keyBuffer.length !== derivedBuffer.length) return false;
  return crypto.timingSafeEqual(keyBuffer, derivedBuffer);
}

function parseCookies(req) {
  const header = req.headers.cookie;
  const cookies = {};
  if (!header) return cookies;
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx > -1) {
      const k = part.slice(0, idx).trim();
      const v = decodeURIComponent(part.slice(idx + 1).trim());
      cookies[k] = v;
    }
  }
  return cookies;
}

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sessionId = cookies.sid;
  if (!sessionId) {
    return res.status(401).json({ error: "Not authenticated" });
  }

  const session = sessions.get(sessionId);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return res.status(401).json({ error: "Session expired or invalid" });
  }

  req.session = session;
  next();
}

app.post("/login", (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get(String(email || "").toLowerCase());

  if (!user || !verifyPassword(String(password || ""), user.passwordHash)) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  const ttlMs = 1000 * 60 * 60 * 24; // 24 hours
  sessions.set(sessionId, {
    id: sessionId,
    userId: user.id,
    email: user.email,
    expiresAt: Date.now() + ttlMs
  });

  // Note: add "; Secure" when serving over HTTPS in production
  res.setHeader(
    "Set-Cookie",
    `sid=${encodeURIComponent(sessionId)}; HttpOnly; SameSite=Lax; Path=/; Max-Age=86400`
  );
  return res.json({ message: "Logged in", userId: user.id });
});

app.get("/profile", requireSession, (req, res) => {
  return res.json({
    userId: req.session.userId,
    email: req.session.email,
    expiresAt: new Date(req.session.expiresAt).toISOString()
  });
});

app.post("/logout", requireSession, (req, res) => {
  sessions.delete(req.session.id);
  res.setHeader("Set-Cookie", "sid=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0");
  return res.json({ message: "Logged out" });
});

const port = process.env.PORT || 3000;
app.listen(port, () => {
  console.log(`Server running on http://localhost:${port}`);
});
