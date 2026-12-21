use anyhow::{Context, Result};
use rusqlite::{params, Connection};
use std::fs::File;
use std::io::Write;
use std::path::Path;

pub struct Expense {
    pub id: i64,
    pub amount: f64,
    pub category: String,
    pub note: String,
    pub date: String,
}

pub struct CategorySummary {
    pub category: String,
    pub count: i64,
    pub total: f64,
}

pub fn init_db(db_path: &Path) -> Result<Connection> {
    let conn = Connection::open(db_path)
        .with_context(|| format!("Failed to open SQLite database at {}", db_path.display()))?;

    conn.execute_batch(
        "
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount REAL NOT NULL CHECK (amount > 0),
            category TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL DEFAULT (DATE('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category);
        CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date);
        ",
    )
    .context("Failed to initialize expenses schema")?;

    Ok(conn)
}

pub fn add_expense(
    conn: &Connection,
    amount: f64,
    category: &str,
    note: &str,
    date: Option<&str>,
) -> Result<i64> {
    let clean_category = category.trim().to_lowercase();
    let clean_note = note.trim();

    match date {
        Some(d) => {
            conn.execute(
                "INSERT INTO expenses (amount, category, note, date) VALUES (?1, ?2, ?3, ?4)",
                params![amount, clean_category, clean_note, d.trim()],
            )?;
        }
        None => {
            conn.execute(
                "INSERT INTO expenses (amount, category, note) VALUES (?1, ?2, ?3)",
                params![amount, clean_category, clean_note],
            )?;
        }
    }

    Ok(conn.last_insert_rowid())
}

pub fn list_expenses(conn: &Connection, category: Option<&str>) -> Result<Vec<Expense>> {
    let mut rows_out = Vec::new();

    if let Some(cat) = category {
        let mut stmt = conn.prepare(
            "SELECT id, amount, category, note, date FROM expenses WHERE category = ?1 ORDER BY date DESC, id DESC",
        )?;
        let mut rows = stmt.query(params![cat.trim().to_lowercase()])?;
        while let Some(row) = rows.next()? {
            rows_out.push(Expense {
                id: row.get(0)?,
                amount: row.get(1)?,
                category: row.get(2)?,
                note: row.get(3)?,
                date: row.get(4)?,
            });
        }
    } else {
        let mut stmt = conn.prepare(
            "SELECT id, amount, category, note, date FROM expenses ORDER BY date DESC, id DESC",
        )?;
        let mut rows = stmt.query([])?;
        while let Some(row) = rows.next()? {
            rows_out.push(Expense {
                id: row.get(0)?,
                amount: row.get(1)?,
                category: row.get(2)?,
                note: row.get(3)?,
                date: row.get(4)?,
            });
        }
    }

    Ok(rows_out)
}

pub fn summarize_by_category(conn: &Connection) -> Result<Vec<CategorySummary>> {
    let mut stmt = conn.prepare(
        "
        SELECT category, COUNT(*), COALESCE(SUM(amount), 0.0)
        FROM expenses
        GROUP BY category
        ORDER BY SUM(amount) DESC
        ",
    )?;
    let mut rows = stmt.query([])?;
    let mut summary = Vec::new();

    while let Some(row) = rows.next()? {
        summary.push(CategorySummary {
            category: row.get(0)?,
            count: row.get(1)?,
            total: row.get(2)?,
        });
    }

    Ok(summary)
}

pub fn delete_expense(conn: &Connection, id: i64) -> Result<bool> {
    let affected = conn.execute("DELETE FROM expenses WHERE id = ?1", params![id])?;
    Ok(affected > 0)
}

fn escape_csv_field(field: &str) -> String {
    let needs_quotes = field.contains(',') || field.contains('"') || field.contains('\n') || field.contains('\r');
    if needs_quotes {
        format!("\"{}\"", field.replace('"', "\"\""))
    } else {
        field.to_string()
    }
}

pub fn export_csv(conn: &Connection, out_path: &Path) -> Result<usize> {
    let expenses = list_expenses(conn, None)?;
    let mut file = File::create(out_path)
        .with_context(|| format!("Failed to create CSV file at {}", out_path.display()))?;

    writeln!(file, "id,date,category,amount,note")?;
    for exp in &expenses {
        writeln!(
            file,
            "{},{},{},{:.2},{}",
            exp.id,
            escape_csv_field(&exp.date),
            escape_csv_field(&exp.category),
            exp.amount,
            escape_csv_field(&exp.note)
        )?;
    }

    Ok(expenses.len())
}
