from storage import load_tasks, save_tasks
from tasks import TaskManager

def print_menu() -> None:
    print("\n--- Task Manager ---")
    print("1. नया कार्य जोड़ें (Add Task)")
    print("2. सभी कार्य देखें (List All Tasks)")
    print("3. अधूरे कार्य देखें (List Pending Tasks)")
    print("4. कार्य पूरा करें (Complete Task)")
    print("5. कार्य हटाएँ (Delete Task)")
    print("6. सहेजें और बाहर निकलें (Save and Exit)")

def display_tasks(tasks: list) -> None:
    if not tasks:
        print("कोई कार्य नहीं मिला।")
        return
    for t in tasks:
        status = "पूर्ण" if t["completed"] else "बाकी"
        print(f"[{t['id']}] ({status}) [{t['priority']}] {t['title']} - {t['created_at']}")

def run() -> None:
    manager = TaskManager()
    manager.tasks, manager.next_id = load_tasks()

    while True:
        print_menu()
        choice = input("विकल्प चुनें (1-6): ").strip()

        if choice == "1":
            title = input("कार्य का नाम लिखें: ").strip()
            if not title:
                print("कार्य का नाम खाली नहीं हो सकता।")
                continue
            priority = input("प्राथमिकता (low/medium/high) [medium]: ").strip() or "medium"
            task = manager.add_task(title, priority)
            save_tasks(manager.tasks, manager.next_id)
            print(f"कार्य जोड़ा गया (ID: {task['id']})।")

        elif choice == "2":
            display_tasks(manager.list_tasks(show_completed=True))

        elif choice == "3":
            display_tasks(manager.list_tasks(show_completed=False))

        elif choice == "4":
            raw_id = input("पूरा करने के लिए Task ID लिखें: ").strip()
            if raw_id.isdigit() and manager.complete_task(int(raw_id)):
                save_tasks(manager.tasks, manager.next_id)
                print("कार्य पूर्ण चिह्नित किया गया।")
            else:
                print("मान्य Task ID नहीं मिला।")

        elif choice == "5":
            raw_id = input("हटाने के लिए Task ID लिखें: ").strip()
            if raw_id.isdigit() and manager.delete_task(int(raw_id)):
                save_tasks(manager.tasks, manager.next_id)
                print("कार्य हटाया गया।")
            else:
                print("मान्य Task ID नहीं मिला।")

        elif choice == "6":
            save_tasks(manager.tasks, manager.next_id)
            print("डेटा सहेजा गया। अलविदा!")
            break

        else:
            print("कृपया 1 से 6 के बीच सही विकल्प चुनें।")

if __name__ == "__main__":
    run()
