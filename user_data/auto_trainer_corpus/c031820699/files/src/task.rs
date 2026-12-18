use std::fs;
use std::io;
use std::path::Path;

#[derive(Debug, Clone)]
pub struct Task {
    pub id: u64,
    pub title: String,
    pub done: bool,
}

#[derive(Debug, Default)]
pub struct TaskStore {
    pub next_id: u64,
    pub tasks: Vec<Task>,
}

impl TaskStore {
    pub fn load_from_file(path: &Path) -> io::Result<Self> {
        if !path.exists() {
            return Ok(Self {
                next_id: 1,
                tasks: Vec::new(),
            });
        }
        let content = fs::read_to_string(path)?;
        parse_store(&content).map_err(|msg| io::Error::new(io::ErrorKind::InvalidData, msg))
    }

    pub fn save_to_file(&self, path: &Path) -> io::Result<()> {
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent)?;
            }
        }
        let json = self.to_json();
        fs::write(path, json)
    }

    pub fn add_task(&mut self, title: String) -> u64 {
        if self.next_id == 0 {
            self.next_id = 1;
        }
        let id = self.next_id;
        self.next_id += 1;
        self.tasks.push(Task {
            id,
            title,
            done: false,
        });
        id
    }

    pub fn mark_done(&mut self, id: u64) -> bool {
        if let Some(task) = self.tasks.iter_mut().find(|t| t.id == id) {
            task.done = true;
            true
        } else {
            false
        }
    }

    pub fn delete_task(&mut self, id: u64) -> bool {
        let before = self.tasks.len();
        self.tasks.retain(|t| t.id != id);
        self.tasks.len() != before
    }

    pub fn to_json(&self) -> String {
        let mut out = String::from("{\n");
        out.push_str(&format!("  \"next_id\": {},\n", self.next_id));
        out.push_str("  \"tasks\": [\n");
        for (i, t) in self.tasks.iter().enumerate() {
            let comma = if i + 1 < self.tasks.len() { "," } else { "" };
            out.push_str(&format!(
                "    {{ \"id\": {}, \"title\": \"{}\", \"done\": {} }}{}\n",
                t.id,
                escape_json(&t.title),
                t.done,
                comma
            ));
        }
        out.push_str("  ]\n}\n");
        out
    }
}

fn escape_json(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn parse_store(input: &str) -> Result<TaskStore, String> {
    let trimmed = input.trim();
    if trimmed.is_empty() {
        return Ok(TaskStore {
            next_id: 1,
            tasks: Vec::new(),
        });
    }
    let next_id = extract_u64(trimmed, "\"next_id\"").unwrap_or(1).max(1);
    let mut tasks = Vec::new();
    let Some(tasks_pos) = trimmed.find("\"tasks\"") else {
        return Ok(TaskStore { next_id, tasks });
    };
    let Some(arr_start) = trimmed[tasks_pos..].find('[') else {
        return Err("tasks配列の開始が見つかりません。".to_string());
    };
    let arr_slice = &trimmed[tasks_pos + arr_start + 1..];
    let mut cursor = 0;
    while let Some(rel_open) = arr_slice[cursor..].find('{') {
        let obj_start = cursor + rel_open;
        let Some(rel_close) = arr_slice[obj_start..].find('}') else {
            return Err("タスクオブジェクトの終端が見つかりません。".to_string());
        };
        let obj_str = &arr_slice[obj_start..=obj_start + rel_close];
        let id = extract_u64(obj_str, "\"id\"").ok_or("idの解析に失敗しました。")?;
        let title = extract_string(obj_str, "\"title\"").ok_or("titleの解析に失敗しました。")?;
        let done = extract_bool(obj_str, "\"done\"").unwrap_or(false);
        tasks.push(Task { id, title, done });
        cursor = obj_start + rel_close + 1;
    }
    Ok(TaskStore { next_id, tasks })
}

fn extract_u64(src: &str, key: &str) -> Option<u64> {
    let pos = src.find(key)?;
    let colon = src[pos + key.len()..].find(':')?;
    let after = src[pos + key.len() + colon + 1..].trim_start();
    let digits: String = after.chars().take_while(|c| c.is_ascii_digit()).collect();
    if digits.is_empty() {
        None
    } else {
        digits.parse::<u64>().ok()
    }
}

fn extract_bool(src: &str, key: &str) -> Option<bool> {
    let pos = src.find(key)?;
    let colon = src[pos + key.len()..].find(':')?;
    let after = src[pos + key.len() + colon + 1..].trim_start();
    if after.starts_with("true") {
        Some(true)
    } else if after.starts_with("false") {
        Some(false)
    } else {
        None
    }
}

fn extract_string(src: &str, key: &str) -> Option<String> {
    let pos = src.find(key)?;
    let colon = src[pos + key.len()..].find(':')?;
    let after = src[pos + key.len() + colon + 1..].trim_start();
    if !after.starts_with('"') {
        return None;
    }
    let mut out = String::new();
    let mut chars = after[1..].chars();
    while let Some(c) = chars.next() {
        match c {
            '"' => return Some(out),
            '\\' => match chars.next()? {
                '"' => out.push('"'),
                '\\' => out.push('\\'),
                'n' => out.push('\n'),
                'r' => out.push('\r'),
                't' => out.push('\t'),
                'u' => {
                    let hex: String = chars.by_ref().take(4).collect();
                    if hex.len() != 4 {
                        return None;
                    }
                    let code = u32::from_str_radix(&hex, 16).ok()?;
                    let ch = char::from_u32(code)?;
                    out.push(ch);
                }
                other => out.push(other),
            },
            other => out.push(other),
        }
    }
    None
}
