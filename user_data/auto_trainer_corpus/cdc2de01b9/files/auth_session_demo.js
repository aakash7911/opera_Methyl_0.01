const express = require("express");
const crypto = require("crypto");

const app = express();
app.use(express.json());

// Demo in-memory stores (production mein DB + Redis use karein)
const users = new Map();
const sessions = new Map();

function hashPassword(password, salt = crypto.randomBytes(16).toString("hex")) {
  // Demo ke liye scrypt; production mein Argon2id ya bcrypt prefer karein
  const derived = crypto.scryptSync(password, salt, 64).toString("hex");
  return `${salt}:${derived}`;
}

function verifyPassword(password, storedHash) {
  const [salt, key] = storedHash.split(":");
  const derived = crypto.scryptSync(password, salt, 64);
  const keyBuf = Buffer.from(key, "hex");
  if (derived.length !== keyBuf.length) return false;
  return crypto.timingSafeEqual(derived, keyBuf);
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

// Seed demo user
users.set("riya@example.com", {
  id: "usr_101",
  email: "riya@example.com",
  passwordHash: hashPassword("StrongPass#2026"),
});

app.post("/login", (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get((email || "").toLowerCase());

  if (!user || !verifyPassword(password || "", user.passwordHash)) {
    return res.status(401).json({ error: "Invalid email or password" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  const now = Date.now();
  const ttlMs = 1000 * 60 * 60; // 1 hour

  sessions.set(sessionId, {
    userId: user.id,
    createdAt: now,
    expiresAt: now + ttlMs,
  });

  // Production mein Secure flag hamesha true rakhein (HTTPS ke saath)
  const isHttps = req.secure || req.headers["x-forwarded-proto"] === "https";
  const cookieFlags = [
    `sid=${encodeURIComponent(sessionId)}`,
    "HttpOnly",
    "Path=/",
    "SameSite=Lax",
    `Max-Age=${Math.floor(ttlMs / 1000)}`,
    isHttps ? "Secure" : "",
  ]
    .filter(Boolean)
    .join("; ");

  res.setHeader("Set-Cookie", cookieFlags);
  return res.json({ message: "Logged in", userId: user.id });
});

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sessionId = cookies.sid;

  if (!sessionId) {
    return res.status(401).json({ error: "Session missing" });
  }

  const session = sessions.get(sessionId);
  if (!session) {
    return res.status(401).json({ error: "Invalid session" });
  }

  if (Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return res.status(401).json({ error: "Session expired" });
  }

  req.session = session;
  return next();
}

app.get("/me", requireSession, (req, res) => {
  return res.json({
    authenticated: true,
    userId: req.session.userId,
    expiresAt: req.session.expiresAt,
  });
});

app.post("/logout", requireSession, (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) {
    sessions.delete(cookies.sid);
  }
  res.setHeader("Set-Cookie", "sid=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Auth server running on http://localhost:3000");
});
