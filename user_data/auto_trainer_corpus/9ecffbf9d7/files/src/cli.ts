import { addTask, getOverdueTasks, listTasks, toggleTask } from "./taskService.js";

function printHelp(): void {
  console.log("使い方:");
  console.log("  add <タイトル> <YYYY-MM-DD>  タスクを追加");
  console.log("  list                          全タスクを表示");
  console.log("  toggle <ID>                   完了状態を切り替え");
  console.log("  overdue                       未完了かつ期限切れのタスクを表示");
}

function main(): void {
  const [, , command, ...args] = process.argv;

  if (!command) {
    printHelp();
    return;
  }

  switch (command) {
    case "add": {
      const [title, dueDate] = args;
      if (!title || !dueDate || !/^\d{4}-\d{2}-\d{2}$/.test(dueDate)) {
        console.error("エラー: add <タイトル> <YYYY-MM-DD> の形式で指定してください。");
        process.exitCode = 1;
        return;
      }
      const created = addTask(title, dueDate);
      console.log(`追加しました: [${created.id}] ${created.title} (期限: ${created.dueDate})`);
      break;
    }
    case "list": {
      const tasks = listTasks();
      if (tasks.length === 0) {
        console.log("タスクはありません。");
        return;
      }
      for (const task of tasks) {
        const status = task.completed ? "[完了]" : "[未完了]";
        console.log(`${status} #${task.id} ${task.title} (期限: ${task.dueDate})`);
      }
      break;
    }
    case "toggle": {
      const id = Number(args[0]);
      if (!Number.isInteger(id) || id <= 0) {
        console.error("エラー: 有効なタスクIDを指定してください。");
        process.exitCode = 1;
        return;
      }
      const updated = toggleTask(id);
      if (!updated) {
        console.error(`エラー: ID ${id} のタスクが見つかりません。`);
        process.exitCode = 1;
        return;
      }
      console.log(`更新しました: #${updated.id} ${updated.title} -> ${updated.completed ? "完了" : "未完了"}`);
      break;
    }
    case "overdue": {
      const overdue = getOverdueTasks();
      if (overdue.length === 0) {
        console.log("期限切れの未完了タスクはありません。");
        return;
      }
      for (const task of overdue) {
        console.log(`[期限切れ] #${task.id} ${task.title} (期限: ${task.dueDate})`);
      }
      break;
    }
    default:
      printHelp();
  }
}

main();
