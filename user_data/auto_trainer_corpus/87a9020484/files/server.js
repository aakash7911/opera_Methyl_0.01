const http = require('http');
const fs = require('fs');
const path = require('path');

const PORT = 3000;
let tasks = [
  { id: 1, title: 'प्रोजेक्ट की रूपरेखा तैयार करें', done: false }
];
let nextId = 2;

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/') {
    const htmlPath = path.join(__dirname, 'index.html');
    fs.readFile(htmlPath, 'utf8', (err, data) => {
      if (err) {
        res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('फ़ाइल पढ़ने में त्रुटि हुई');
        return;
      }
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end(data);
    });
    return;
  }

  if (req.method === 'GET' && req.url === '/api/tasks') {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(tasks));
    return;
  }

  if (req.method === 'POST' && req.url === '/api/tasks') {
    let body = '';
    req.on('data', chunk => { body += chunk.toString(); });
    req.on('end', () => {
      try {
        const parsed = JSON.parse(body);
        const title = (parsed.title || '').trim();
        if (!title) {
          res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
          res.end(JSON.stringify({ error: 'टास्क का नाम आवश्यक है' }));
          return;
        }
        const task = { id: nextId++, title, done: false };
        tasks.push(task);
        res.writeHead(201, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify(task));
      } catch {
        res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ error: 'अमान्य JSON डेटा' }));
      }
    });
    return;
  }

  if (req.method === 'PATCH' && req.url.startsWith('/api/tasks/')) {
    const id = Number(req.url.split('/').pop());
    const task = tasks.find(t => t.id === id);
    if (!task) {
      res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: 'टास्क नहीं मिला' }));
      return;
    }
    task.done = !task.done;
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(task));
    return;
  }

  if (req.method === 'DELETE' && req.url.startsWith('/api/tasks/')) {
    const id = Number(req.url.split('/').pop());
    const initialLength = tasks.length;
    tasks = tasks.filter(t => t.id !== id);
    if (tasks.length === initialLength) {
      res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: 'टास्क नहीं मिला' }));
      return;
    }
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify({ deleted: id }));
    return;
  }

  res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end('नहीं मिला');
});

server.listen(PORT, () => {
  console.log(`सर्वर http://localhost:${PORT} पर चल रहा है`);
});
