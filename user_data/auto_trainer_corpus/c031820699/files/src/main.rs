use std::env;
use std::fs;
use std::io::{self, Write};
use std::path::PathBuf;

mod task;
use task::{Task, TaskStore};

fn store_path() -> PathBuf {
    if let Ok(custom) = env::var("METHYL_TASKS_FILE") {
        if !custom.trim().is_empty() {
            return PathBuf::from(custom);
        }
    }
    let mut path = env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    path.push("tasks_store.json");
    path
}

fn print_usage() {
    println!("使い方:");
    println!("  add <タイトル>     新しいタスクを追加");
    println!("  list               タスク一覧を表示");
    println!("  done <ID>          指定IDのタスクを完了にする");
    println!("  delete <ID>        指定IDのタスクを削除する");
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    let path = store_path();
    let mut store = match TaskStore::load_from_file(&path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("読み込みエラー ({}): {}", path.display(), e);
            std::process::exit(1);
        }
    };

    if args.is_empty() {
        print_usage();
        return;
    }

    let result: Result<(), String> = match args[0].as_str() {
        "add" => {
            let title = args[1..].join(" ").trim().to_string();
            if title.is_empty() {
                Err("タスクのタイトルを指定してください。".to_string())
            } else {
                let id = store.add_task(title);
                println!("タスクを追加しました (ID: {})", id);
                Ok(())
            }
        }
        "list" => {
            if store.tasks.is_empty() {
                println!("登録されているタスクはありません。");
            } else {
                for t in &store.tasks {
                    let mark = if t.done { "[x]" } else { "[ ]" };
                    println!("{} #{}: {}", mark, t.id, t.title);
                }
            }
            Ok(())
        }
        "done" => {
            let Some(id_str) = args.get(1) else {
                return eprintln!("完了にするタスクのIDを指定してください。");
            };
            let Ok(id) = id_str.parse::<u64>() else {
                return eprintln!("IDは数値で指定してください: {}", id_str);
            };
            if store.mark_done(id) {
                println!("タスク #{} を完了にしました。", id);
                Ok(())
            } else {
                Err(format!("ID #{} のタスクが見つかりません。", id))
            }
        }
        "delete" => {
            let Some(id_str) = args.get(1) else {
                return eprintln!("削除するタスクのIDを指定してください。");
            };
            let Ok(id) = id_str.parse::<u64>() else {
                return eprintln!("IDは数値で指定してください: {}", id_str);
            };
            if store.delete_task(id) {
                println!("タスク #{} を削除しました。", id);
                Ok(())
            } else {
                Err(format!("ID #{} のタスクが見つかりません。", id))
            }
        }
        _ => {
            print_usage();
            Ok(())
        }
    };

    if let Err(msg) = result {
        eprintln!("エラー: {}", msg);
        std::process::exit(1);
    }

    if let Err(e) = store.save_to_file(&path) {
        eprintln!("保存エラー ({}): {}", path.display(), e);
        std::process::exit(1);
    }

    let _ = io::stdout().flush();
}
