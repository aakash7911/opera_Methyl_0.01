import sys
from task_manager import add_task, complete_task, list_tasks

def print_usage() -> None:
    print("उपयोग:")
    print("  python main.py add \"कार्य का शीर्षक\"")
    print("  python main.py list")
    print("  python main.py done <id>")

def main() -> None:
    if len(sys.argv) < 2:
        print_usage()
        return

    command = sys.argv[1].lower()

    if command == "add":
        if len(sys.argv) < 3:
            print("कृपया कार्य का शीर्षक दें।")
            return
        title = " ".join(sys.argv[2:])
        task = add_task(title)
        print(f"कार्य जोड़ा गया: #{task['id']} - {task['title']}")

    elif command == "list":
        tasks = list_tasks()
        if not tasks:
            print("कोई कार्य नहीं मिला।")
            return
        for task in tasks:
            status = "पूरा" if task["done"] else "बाकी"
            print(f"#{task['id']} ({status}) - {task['title']} [{task['created_at']}]")

    elif command == "done":
        if len(sys.argv) < 3 or not sys.argv[2].isdigit():
            print("कृपया सही कार्य ID दें।")
            return
        task_id = int(sys.argv[2])
        updated = complete_task(task_id)
        if updated:
            print(f"कार्य पूरा हुआ: #{updated['id']} - {updated['title']}")
        else:
            print(f"ID #{task_id} वाला कोई कार्य नहीं मिला।")

    else:
        print_usage()

if __name__ == "__main__":
    main()
