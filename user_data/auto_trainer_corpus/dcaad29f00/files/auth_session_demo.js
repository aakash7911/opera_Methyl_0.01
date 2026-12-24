const crypto = require("crypto");

// Demo in-memory stores (production mein database/Redis use karein)
const users = new Map();
const sessions = new Map();

function hashPassword(password, salt = crypto.randomBytes(16).toString("hex")) {
  const derivedKey = crypto.scryptSync(password, salt, 64).toString("hex");
  return `${salt}:${derivedKey}`;
}

function verifyPassword(password, storedHash) {
  const [salt, originalHex] = storedHash.split(":");
  if (!salt || !originalHex) return false;
  const derivedBuf = crypto.scryptSync(password, salt, 64);
  const originalBuf = Buffer.from(originalHex, "hex");
  if (derivedBuf.length !== originalBuf.length) return false;
  return crypto.timingSafeEqual(derivedBuf, originalBuf);
}

// Sample user register
users.set("riya@example.com", {
  id: "usr_101",
  email: "riya@example.com",
  passwordHash: hashPassword("StrongPass!23"),
});

function login(email, password) {
  const user = users.get(email);
  if (!user || !verifyPassword(password, user.passwordHash)) {
    return { ok: false, error: "Invalid credentials" };
  }

  const sessionId = crypto.randomBytes(32).toString("hex");
  const now = Date.now();
  sessions.set(sessionId, {
    userId: user.id,
    createdAt: now,
    expiresAt: now + 1000 * 60 * 60, // 1 hour
  });

  const cookieHeader = [
    `sid=${sessionId}`,
    "HttpOnly",
    "Secure",
    "SameSite=Lax",
    "Path=/",
    "Max-Age=3600",
  ].join("; ");

  return { ok: true, cookieHeader };
}

function verifySession(sessionId) {
  if (!sessionId) return { valid: false };
  const session = sessions.get(sessionId);
  if (!session) return { valid: false };
  if (Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return { valid: false };
  }
  return { valid: true, userId: session.userId };
}

const res = login("riya@example.com", "StrongPass!23");
console.log("Login result:", res);
const sid = res.cookieHeader.split(";")[0].split("=")[1];
console.log("Session check:", verifySession(sid));
