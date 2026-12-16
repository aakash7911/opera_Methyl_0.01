from storage import add_entry, calculate_summary, load_entries

def print_menu() -> None:
    print("\n=== বাজেট ও খরচ ট্র্যাকার ===")
    print("1. আয় যোগ করুন")
    print("2. খরচ যোগ করুন")
    print("3. সারসংক্ষেপ দেখুন")
    print("4. সব এন্ট্রি দেখুন")
    print("5. বের হন")

def prompt_amount() -> float:
    while True:
        raw = input("পরিমাণ লিখুন: ").strip()
        try:
            value = float(raw)
            if value <= 0:
                print("পরিমাণ শূন্যের চেয়ে বড় হতে হবে।")
                continue
            return value
        except ValueError:
            print("সঠিক সংখ্যা লিখুন।")

def show_entries() -> None:
    entries = load_entries()
    if not entries:
        print("কোনো এন্ট্রি পাওয়া যায়নি।")
        return
    for item in entries:
        kind = "আয়" if item["type"] == "income" else "খরচ"
        print(f"#{item['id']} | {kind} | {item['amount']:.2f} | {item['note']}")

def show_summary() -> None:
    entries = load_entries()
    summary = calculate_summary(entries)
    print(f"মোট আয়: {summary['income']:.2f}")
    print(f"মোট খরচ: {summary['expense']:.2f}")
    print(f"বর্তমান ব্যালেন্স: {summary['balance']:.2f}")

def run() -> None:
    while True:
        print_menu()
        choice = input("অপশন বেছে নিন (1-5): ").strip()
        if choice == "1":
            amount = prompt_amount()
            note = input("আয়ের বিবরণ লিখুন: ")
            entry = add_entry("income", amount, note)
            print(f"আয় সংরক্ষিত হয়েছে (#{entry['id']})।")
        elif choice == "2":
            amount = prompt_amount()
            note = input("খরচের বিবরণ লিখুন: ")
            entry = add_entry("expense", amount, note)
            print(f"খরচ সংরক্ষিত হয়েছে (#{entry['id']})।")
        elif choice == "3":
            show_summary()
        elif choice == "4":
            show_entries()
        elif choice == "5":
            print("ধন্যবাদ, বিদায়!")
            break
        else:
            print("ভুল অপশন, ১ থেকে ৫-এর মধ্যে একটি সংখ্যা দিন।")

if __name__ == "__main__":
    run()
