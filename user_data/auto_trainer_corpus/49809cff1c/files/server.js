const express = require("express");
const crypto = require("crypto");
const cookieParser = require("cookie-parser");

const app = express();
app.use(express.json());
app.use(cookieParser());

const users = new Map([
  [
    "alice@example.com",
    {
      id: "u_101",
      passwordHash: crypto.scryptSync("CorrectHorseBatteryStaple", "salt_demo", 64).toString("hex"),
      salt: "salt_demo"
    }
  ]
]);

const sessions = new Map();
const SESSION_TTL_MS = 1000 * 60 * 30;

function verifyPassword(plain, user) {
  const derived = crypto.scryptSync(plain, user.salt, 64);
  const stored = Buffer.from(user.passwordHash, "hex");
  if (derived.length !== stored.length) return false;
  return crypto.timingSafeEqual(derived, stored);
}

function requireAuth(req, res, next) {
  const sid = req.cookies.sid;
  if (!sid || !sessions.has(sid)) {
    return res.status(401).json({ error: "Unauthorized" });
  }

  const session = sessions.get(sid);
  if (Date.now() > session.expiresAt) {
    sessions.delete(sid);
    res.clearCookie("sid");
    return res.status(401).json({ error: "Session expired" });
  }

  session.expiresAt = Date.now() + SESSION_TTL_MS;
  req.session = session;
  next();
}

app.post("/login", (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get(email);

  if (!user || !password || !verifyPassword(password, user)) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sid = crypto.randomBytes(32).toString("hex");
  sessions.set(sid, {
    userId: user.id,
    email,
    expiresAt: Date.now() + SESSION_TTL_MS
  });

  res.cookie("sid", sid, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    maxAge: SESSION_TTL_MS
  });

  res.json({ message: "Logged in", userId: user.id });
});

app.get("/profile", requireAuth, (req, res) => {
  res.json({ userId: req.session.userId, email: req.session.email });
});

app.post("/logout", requireAuth, (req, res) => {
  sessions.delete(req.cookies.sid);
  res.clearCookie("sid");
  res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Auth server running on http://localhost:3000");
});
