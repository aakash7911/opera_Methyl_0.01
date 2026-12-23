const crypto = require("crypto");
const express = require("express");

const app = express();
app.use(express.json());

// Demo ke liye in-memory store; production mein Redis ya database use karein
const users = new Map([
  [
    "alice@example.com",
    {
      id: "usr_101",
      // Production mein bcrypt ya argon2id hash store karein
      passwordHash: crypto.createHash("sha256").update("StrongPass123!").digest("hex"),
    },
  ],
]);

const sessions = new Map();
const SESSION_TTL_MS = 1000 * 60 * 60 * 24; // 24 hours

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

function verifyPassword(plain, expectedHash) {
  const actual = crypto.createHash("sha256").update(plain).digest("hex");
  return crypto.timingSafeEqual(Buffer.from(actual), Buffer.from(expectedHash));
}

app.post("/login", (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get((email || "").toLowerCase());

  if (!user || !password || !verifyPassword(password, user.passwordHash)) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  sessions.set(sessionId, {
    userId: user.id,
    expiresAt: Date.now() + SESSION_TTL_MS,
  });

  res.setHeader(
    "Set-Cookie",
    `sid=${sessionId}; HttpOnly; Path=/; Max-Age=86400; SameSite=Lax`
  );
  return res.json({ message: "Logged in", userId: user.id });
});

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid) {
    return res.status(401).json({ error: "Unauthorized" });
  }

  const session = sessions.get(sid);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sid);
    return res.status(401).json({ error: "Session expired" });
  }

  req.session = session;
  next();
}

app.get("/profile", requireSession, (req, res) => {
  return res.json({ userId: req.session.userId, status: "Session verified" });
});

app.post("/logout", (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) {
    sessions.delete(cookies.sid);
  }
  res.setHeader("Set-Cookie", "sid=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
