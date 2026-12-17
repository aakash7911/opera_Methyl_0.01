const express = require('express');
const crypto = require('crypto');

const app = express();
app.use(express.json());

// Demo in-memory stores (use a real database + Redis in production)
const users = new Map();
const sessions = new Map();

function hashPassword(password, salt = crypto.randomBytes(16).toString('hex')) {
  const derivedKey = crypto.scryptSync(password, salt, 64).toString('hex');
  return `${salt}:${derivedKey}`;
}

function verifyPassword(password, storedHash) {
  const [salt, keyHex] = storedHash.split(':');
  if (!salt || !keyHex) return false;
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

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sessionId = cookies.sid;
  if (!sessionId) {
    return res.status(401).json({ error: 'Not authenticated' });
  }

  const session = sessions.get(sessionId);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sessionId);
    return res.status(401).json({ error: 'Session expired or invalid' });
  }

  req.session = session;
  next();
}

// Seed a demo user: email = user@example.com, password = StrongPassword123!
users.set('user@example.com', {
  id: 'u_101',
  email: 'user@example.com',
  passwordHash: hashPassword('StrongPassword123!'),
});

app.post('/login', (req, res) => {
  const { email, password } = req.body || {};
  const user = users.get(String(email || '').toLowerCase());

  if (!user || !verifyPassword(String(password || ''), user.passwordHash)) {
    return res.status(401).json({ error: 'Invalid credentials' });
  }

  const sessionId = crypto.randomBytes(32).toString('hex');
  const ttlMs = 1000 * 60 * 60; // 1 hour

  sessions.set(sessionId, {
    userId: user.id,
    email: user.email,
    expiresAt: Date.now() + ttlMs,
  });

  // Note: add "; Secure" in production over HTTPS
  res.setHeader(
    'Set-Cookie',
    `sid=${sessionId}; HttpOnly; SameSite=Lax; Path=/; Max-Age=3600`
  );
  return res.json({ message: 'Logged in', user: { id: user.id, email: user.email } });
});

app.get('/profile', requireSession, (req, res) => {
  return res.json({
    userId: req.session.userId,
    email: req.session.email,
    expiresAt: req.session.expiresAt,
  });
});

app.post('/logout', requireSession, (req, res) => {
  const cookies = parseCookies(req);
  if (cookies.sid) {
    sessions.delete(cookies.sid);
  }
  res.setHeader('Set-Cookie', 'sid=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0');
  return res.json({ message: 'Logged out' });
});

app.listen(3000, () => {
  console.log('Server running on http://localhost:3000');
});
