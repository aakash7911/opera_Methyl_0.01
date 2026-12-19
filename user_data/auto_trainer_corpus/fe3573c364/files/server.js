const express = require('express');
const db = require('./db');

const app = express();
const PORT = process.env.PORT || 3000;

app.use(express.json());

// Get all books
app.get('/books', (req, res) => {
  db.all('SELECT * FROM books', [], (err, rows) => {
    if (err) {
      return res.status(500).json({ error: err.message });
    }
    res.json({ books: rows });
  });
});

// Get single book by ID
app.get('/books/:id', (req, res) => {
  const { id } = req.params;
  db.get('SELECT * FROM books WHERE id = ?', [id], (err, row) => {
    if (err) {
      return res.status(500).json({ error: err.message });
    }
    if (!row) {
      return res.status(404).json({ error: 'Book not found' });
    }
    res.json({ book: row });
  });
});

// Create a new book
app.post('/books', (req, res) => {
  const { title, author, price, stock } = req.body;
  if (!title || !author || typeof price !== 'number') {
    return res.status(400).json({ error: 'title, author, and numeric price are required' });
  }

  const sql = 'INSERT INTO books (title, author, price, stock) VALUES (?, ?, ?, ?)';
  const params = [title, author, price, typeof stock === 'number' ? stock : 0];

  db.run(sql, params, function (err) {
    if (err) {
      return res.status(500).json({ error: err.message });
    }
    res.status(201).json({
      id: this.lastID,
      title,
      author,
      price,
      stock: params[3]
    });
  });
});

// Update an existing book
app.put('/books/:id', (req, res) => {
  const { id } = req.params;
  const { title, author, price, stock } = req.body;

  db.get('SELECT * FROM books WHERE id = ?', [id], (err, existing) => {
    if (err) {
      return res.status(500).json({ error: err.message });
    }
    if (!existing) {
      return res.status(404).json({ error: 'Book not found' });
    }

    const updatedTitle = title !== undefined ? title : existing.title;
    const updatedAuthor = author !== undefined ? author : existing.author;
    const updatedPrice = price !== undefined ? price : existing.price;
    const updatedStock = stock !== undefined ? stock : existing.stock;

    const sql = 'UPDATE books SET title = ?, author = ?, price = ?, stock = ? WHERE id = ?';
    db.run(sql, [updatedTitle, updatedAuthor, updatedPrice, updatedStock, id], function (updateErr) {
      if (updateErr) {
        return res.status(500).json({ error: updateErr.message });
      }
      res.json({
        id: Number(id),
        title: updatedTitle,
        author: updatedAuthor,
        price: updatedPrice,
        stock: updatedStock
      });
    });
  });
});

// Delete a book
app.delete('/books/:id', (req, res) => {
  const { id } = req.params;
  db.run('DELETE FROM books WHERE id = ?', [id], function (err) {
    if (err) {
      return res.status(500).json({ error: err.message });
    }
    if (this.changes === 0) {
      return res.status(404).json({ error: 'Book not found' });
    }
    res.json({ message: 'Book deleted successfully', id: Number(id) });
  });
});

app.listen(PORT, () => {
  console.log(`Bookstore API running at http://localhost:${PORT}`);
});
