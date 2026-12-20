const express = require('express');
const crypto = require('crypto');
const { promisify } = require('util');

const scryptAsync = promisify(crypto.scrypt);
const app = express();
app.use(express.json());

// Demo in-memory stores (use a real database + Redis in production)
const users = new Map();
const sessions = new Map();

function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString('hex');
  return scryptAsync(password, salt, 64).then((buf) => `${salt}:${buf.toString('hex')}`);
}

async function verifyPassword(password, storedHash) {
  const [salt, keyHex] = storedHash.split(':');
  const keyBuf = Buffer.from(keyHex, 'hex');
  const derivedBuf = await scryptAsync(password, salt, 64);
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

// Seed one demo user: username "akash", password "StrongPass123!"
(async () => {
  users.set('akash', {
    username: 'akash',
    passwordHash: await hashPassword('StrongPass123!'),
  });
})();

app.post('/login', async (req, res) => {
  const { username, password } = req.body || {};
  const user = users.get(username);

  if (!user || !(await verifyPassword(password || '', user.passwordHash))) {
    return res.status(401).json({ error: 'Invalid credentials' });
  }

  const sessionId = crypto.randomBytes(32).toString('hex');
  const now = Date.now();
  const ttlMs = 1000 * 60 * 60; // 1 hour

  sessions.set(sessionId, {
    username: user.username,
    createdAt: now,
    expiresAt: now + ttlMs,
  });

  // Note: add "; Secure" when serving over HTTPS
  res.setHeader(
    'Set-Cookie',
    `sid=${sessionId}; HttpOnly; Path=/; SameSite=Lax; Max-Age=3600`
  );
  return res.json({ message: 'Logged in', username: user.username });
});

function requireSession(req, res, next) {
  const cookies = parseCookies(req);
  const sid = cookies.sid;
  if (!sid) {
    return res.status(401).json({ error: 'Missing session' });
  }

  const session = sessions.get(sid);
  if (!session || Date.now() > session.expiresAt) {
    sessions.delete(sid);
    return res.status(401).json({ error: 'Invalid or expired session' });
  }

  req.session = session;
  return next();
}

app.get('/profile', requireSession, (req, res) => {
  return res.json({
    username: req.session.username,
    expiresAt: new Date(req.session.expiresAt).toISOString(),
  });
});

app.post('/logout', requireSession, (req, res) => {
  const sid = parseCookies(req).sid;
  sessions.delete(sid);
  res.setHeader('Set-Cookie', 'sid=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0');
  return res.json({ message: 'Logged out' });
});

app.listen(3000, () => {
  console.log('Auth demo running on http://localhost:3000');
});
