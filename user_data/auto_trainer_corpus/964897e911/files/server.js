const express = require("express");
const crypto = require("crypto");

const app = express();
app.use(express.json());

// Demo user with salted scrypt hash (password: "MySecurePass123!")
const salt = crypto.randomBytes(16).toString("hex");
const demoUser = {
  id: "u_101",
  email: "user@example.com",
  salt,
  passwordHash: crypto.scryptSync("MySecurePass123!", salt, 64).toString("hex"),
};

// In-memory session store (production mein Redis ya database use karein)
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
  if (!sid) {
    return res.status(401).json({ error: "Session missing" });
  }

  const session = sessions.get(sid);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sid);
    return res.status(401).json({ error: "Session invalid or expired" });
  }

  req.session = session;
  next();
}

app.post("/login", (req, res) => {
  const { email, password } = req.body || {};
  if (email !== demoUser.email || !password || !verifyPassword(password, demoUser)) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sid = crypto.randomBytes(32).toString("hex");
  const ttlMs = 1000 * 60 * 60; // 1 hour
  sessions.set(sid, {
    userId: demoUser.id,
    email: demoUser.email,
    expiresAt: Date.now() + ttlMs,
  });

  res.setHeader(
    "Set-Cookie",
    `sid=${encodeURIComponent(sid)}; HttpOnly; SameSite=Lax; Path=/; Max-Age=3600`
  );
  return res.json({ message: "Logged in safely", userId: demoUser.id });
});

app.get("/profile", requireSession, (req, res) => {
  return res.json({
    message: "Session verified",
    user: { id: req.session.userId, email: req.session.email },
  });
});

app.post("/logout", requireSession, (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) {
    sessions.delete(cookies.sid);
  }
  res.setHeader("Set-Cookie", "sid=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Auth demo running on http://localhost:3000");
});
