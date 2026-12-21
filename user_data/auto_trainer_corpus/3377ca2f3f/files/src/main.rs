mod db;

use anyhow::Result;
use clap::{Parser, Subcommand};
use std::path::PathBuf;

#[derive(Parser)]
#[command(name = "expense", about = "SQLite-backed CLI expense tracker")]
struct Cli {
    #[arg(long, default_value = "expenses.db")]
    db: PathBuf,

    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    Add {
        #[arg(long)]
        amount: f64,
        #[arg(long)]
        category: String,
        #[arg(long, default_value = "")]
        note: String,
        #[arg(long)]
        date: Option<String>,
    },
    List {
        #[arg(long)]
        category: Option<String>,
    },
    Summary,
    Delete {
        #[arg(long)]
        id: i64,
    },
    ExportCsv {
        #[arg(long, default_value = "expenses.csv")]
        out: PathBuf,
    },
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    let conn = db::init_db(&cli.db)?;

    match cli.command {
        Commands::Add {
            amount,
            category,
            note,
            date,
        } => {
            if !amount.is_finite() || amount <= 0.0 {
                anyhow::bail!("Amount must be a positive number");
            }
            let id = db::add_expense(&conn, amount, &category, &note, date.as_deref())?;
            println!("Added expense #{id} ({category}, ${amount:.2})");
        }
        Commands::List { category } => {
            let items = db::list_expenses(&conn, category.as_deref())?;
            if items.is_empty() {
                println!("No expenses found.");
                return Ok(());
            }
            println!("{:<5} {:<12} {:<16} {:<10} NOTE", "ID", "DATE", "CATEGORY", "AMOUNT");
            for item in items {
                println!(
                    "{:<5} {:<12} {:<16} ${:<9.2} {}",
                    item.id, item.date, item.category, item.amount, item.note
                );
            }
        }
        Commands::Summary => {
            let rows = db::summarize_by_category(&conn)?;
            if rows.is_empty() {
                println!("No expenses to summarize.");
                return Ok(());
            }
            let mut grand_total = 0.0;
            println!("{:<18} {:<8} TOTAL", "CATEGORY", "ITEMS");
            for row in rows {
                grand_total += row.total;
                println!("{:<18} {:<8} ${:.2}", row.category, row.count, row.total);
            }
            println!("------------------------------------");
            println!("Grand total: ${grand_total:.2}");
        }
        Commands::Delete { id } => {
            if db::delete_expense(&conn, id)? {
                println!("Deleted expense #{id}.");
            } else {
                println!("Expense #{id} not found.");
            }
        }
        Commands::ExportCsv { out } => {
            let count = db::export_csv(&conn, &out)?;
            println!("Exported {count} expense(s) to {}", out.display());
        }
    }

    Ok(())
}
