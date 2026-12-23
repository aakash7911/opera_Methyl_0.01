const express = require('express');
const crypto = require('crypto');

const app = express();
app.use(express.json());

// Demo ke liye in-memory store (production mein database ya Redis use karein)
const users = new Map();
const sessions = new Map();

function hashPassword(password, salt = crypto.randomBytes(16).toString('hex')) {
  const derived = crypto.scryptSync(password, salt, 64).toString('hex');
  return `${salt}:${derived}`;
}

function verifyPassword(password, storedHash) {
  const [salt, keyHex] = storedHash.split(':');
  const keyBuf = Buffer.from(keyHex, 'hex');
  const derivedBuf = crypto.scryptSync(password, salt, 64);
  if (keyBuf.length !== derivedBuf.length) return false;
  return crypto.timingSafeEqual(keyBuf, derivedBuf);
}

function parseCookies(req) {
  const header = req.headers.cookie || '';
  return Object.fromEntries(
    header
      .split(';')
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const idx = part.indexOf('=');
        return [part.slice(0, idx), decodeURIComponent(part.slice(idx + 1))];
      })
  );
}

// Seed demo user
users.set('riya@example.com', {
  id: 'usr_101',
  email: 'riya@example.com',
  passwordHash: hashPassword('StrongPass#2026'),
});

app.post('/login', (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get((email || '').toLowerCase());

  if (!user || !verifyPassword(password || '', user.passwordHash)) {
    return res.status(401).json({ error: 'Invalid credentials' });
  }

  const sessionId = crypto.randomBytes(32).toString('hex');
  const now = Date.now();
  sessions.set(sessionId, {
    userId: user.id,
    createdAt: now,
    expiresAt: now + 30 * 60 * 1000, // 30 minutes
  });

  // Production mein HTTPS par `Secure` flag zaroor rakhein
  res.setHeader(
    'Set-Cookie',
    `sid=${sessionId}; HttpOnly; Path=/; SameSite=Lax; Max-Age=1800`
  );
  return res.json({ message: 'Logged in securely' });
});

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid) return res.status(401).json({ error: 'Unauthorized' });

  const session = sessions.get(sid);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sid);
    return res.status(401).json({ error: 'Session expired' });
  }

  session.expiresAt = Date.now() + 30 * 60 * 1000;
  req.session = session;
  next();
}

app.get('/profile', requireSession, (req, res) => {
  return res.json({ userId: req.session.userId, status: 'verified' });
});

app.post('/logout', (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) sessions.delete(cookies.sid);
  res.setHeader('Set-Cookie', 'sid=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0');
  return res.json({ message: 'Logged out' });
});

app.listen(3000, () => {
  console.log('Server running on http://localhost:3000');
});
