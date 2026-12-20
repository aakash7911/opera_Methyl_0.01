from storage import NoteStorage

def print_menu() -> None:
    print("\n--- নোট ম্যানেজার ---")
    print("1. নতুন নোট যোগ করুন")
    print("2. সব নোট দেখুন")
    print("3. নোট খুঁজুন")
    print("4. নোট মুছুন")
    print("5. প্রস্থান করুন")

def display_notes(notes: list[dict]) -> None:
    if not notes:
        print("কোনো নোট পাওয়া যায়নি।")
        return
    for note in notes:
        print(f"\nআইডি: {note['id']} | শিরোনাম: {note['title']}")
        print(f"বিস্তারিত: {note['content']}")

def run_app() -> None:
    store = NoteStorage()
    while True:
        print_menu()
        choice = input("আপনার পছন্দ লিখুন (1-5): ").strip()

        if choice == "1":
            title = input("নোটের শিরোনাম: ").strip()
            content = input("নোটের বিস্তারিত: ").strip()
            if not title or not content:
                print("শিরোনাম এবং বিস্তারিত উভয়ই পূরণ করতে হবে।")
                continue
            created = store.add_note(title, content)
            print(f"নোট সংরক্ষিত হয়েছে। আইডি: {created['id']}")

        elif choice == "2":
            display_notes(store.list_notes())

        elif choice == "3":
            keyword = input("অনুসন্ধানের শব্দ লিখুন: ").strip()
            if not keyword:
                print("অনুসন্ধানের জন্য একটি শব্দ লিখুন।")
                continue
            display_notes(store.search_notes(keyword))

        elif choice == "4":
            raw_id = input("যে নোটটি মুছতে চান তার আইডি লিখুন: ").strip()
            if not raw_id.isdigit():
                print("সঠিক সংখ্যাসূচক আইডি দিন।")
                continue
            deleted = store.delete_note(int(raw_id))
            if deleted:
                print("নোটটি সফলভাবে মুছে ফেলা হয়েছে।")
            else:
                print("এই আইডির কোনো নোট পাওয়া যায়নি।")

        elif choice == "5":
            print("ধন্যবাদ, অ্যাপ্লিকেশন বন্ধ করা হচ্ছে।")
            break

        else:
            print("অবৈধ পছন্দ, অনুগ্রহ করে 1 থেকে 5 এর মধ্যে একটি সংখ্যা দিন।")

if __name__ == "__main__":
    run_app()
