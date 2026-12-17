const express = require("express");
const crypto = require("crypto");

const app = express();
app.use(express.json());

// Demo ke liye in-memory stores (production mein database/Redis use karein)
const sessions = new Map();
const DEMO_USER = {
  id: "u_101",
  username: "akash",
  // Demo hash; production mein bcrypt/argon2 use karein
  passwordHash: crypto.createHash("sha256").update("SecretPass123!").digest("hex"),
};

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

app.post("/login", (req, res) => {
  const { username, password } = req.body || {};
  if (typeof username !== "string" || typeof password !== "string") {
    return res.status(400).json({ error: "Invalid request" });
  }

  const incomingHash = crypto.createHash("sha256").update(password).digest("hex");
  const isUserMatch = username === DEMO_USER.username;
  const isPassMatch = crypto.timingSafeEqual(
    Buffer.from(incomingHash, "hex"),
    Buffer.from(DEMO_USER.passwordHash, "hex")
  );

  if (!isUserMatch || !isPassMatch) {
    return res.status(401).json({ error: "Invalid credentials" });
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  sessions.set(sessionId, {
    userId: DEMO_USER.id,
    expiresAt: Date.now() + 1000 * 60 * 60, // 1 hour
  });

  // Production mein HTTPS par `Secure` flag zaroor enable karein
  res.setHeader(
    "Set-Cookie",
    `sid=${sessionId}; HttpOnly; SameSite=Lax; Path=/; Max-Age=3600`
  );
  return res.json({ message: "Logged in" });
});

function verifySession(req, res, next) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid) {
    return res.status(401).json({ error: "Unauthorized" });
  }

  const session = sessions.get(sid);
  if (!session || session.expiresAt < Date.now()) {
    sessions.delete(sid);
    return res.status(401).json({ error: "Session expired or invalid" });
  }

  req.userId = session.userId;
  next();
}

app.get("/profile", verifySession, (req, res) => {
  res.json({ userId: req.userId, status: "Session verified" });
});

app.post("/logout", verifySession, (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) {
    sessions.delete(cookies.sid);
  }
  res.setHeader("Set-Cookie", "sid=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0");
  res.json({ message: "Logged out" });
});

app.listen(3000, () => {
  console.log("Server running on http://localhost:3000");
});
