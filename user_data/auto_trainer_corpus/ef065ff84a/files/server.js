const express = require("express");
const crypto = require("crypto");
const bcrypt = require("bcrypt");

const app = express();
app.use(express.json());

// Demo ke liye in-memory store (production me DB + Redis use karein)
const users = new Map();
const sessions = new Map();

(async () => {
  const passwordHash = await bcrypt.hash("MyStrongPass123!", 12);
  users.set("user@example.com", {
    id: "usr_101",
    email: "user@example.com",
    passwordHash,
  });
})();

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

app.post("/login", async (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get(email);

  if (!user || !(await bcrypt.compare(password || "", user.passwordHash))) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  const expiresAt = Date.now() + 1000 * 60 * 60; // 1 hour

  sessions.set(sessionId, { userId: user.id, expiresAt });

  // Production me HTTPS par 'Secure' zaroor lagayein
  res.setHeader(
    "Set-Cookie",
    `sid=${sessionId}; HttpOnly; Path=/; SameSite=Lax; Max-Age=3600`
  );
  return res.json({ message: "Logged in", userId: user.id });
});

function requireAuth(req, res, next) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid) {
    return res.status(401).json({ error: "Not authenticated" });
  }

  const session = sessions.get(sid);
  if (!session || session.expiresAt < Date.now()) {
    sessions.delete(sid);
    return res.status(401).json({ error: "Session expired or invalid" });
  }

  req.userId = session.userId;
  next();
}

app.get("/profile", requireAuth, (req, res) => {
  return res.json({ message: "Verified session", userId: req.userId });
});

app.post("/logout", (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) {
    sessions.delete(cookies.sid);
  }
  res.setHeader("Set-Cookie", "sid=; HttpOnly; Path=/; Max-Age=0");
  return res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
