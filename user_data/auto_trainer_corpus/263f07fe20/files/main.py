import argparse
from tracker import add_expense, category_summary, list_expenses

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ব্যক্তিগত বাজেট ও খরচ ট্র্যাকার")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_p = subparsers.add_parser("add", help="নতুন খরচ যোগ করুন")
    add_p.add_argument("--amount", type=float, required=True, help="খরচের পরিমাণ")
    add_p.add_argument("--category", type=str, required=True, help="খরচের বিভাগ")
    add_p.add_argument("--note", type=str, default="", help="সংক্ষিপ্ত নোট")

    list_p = subparsers.add_parser("list", help="খরচের তালিকা দেখুন")
    list_p.add_argument("--category", type=str, default=None, help="নির্দিষ্ট বিভাগ অনুযায়ী ফিল্টার")

    subparsers.add_parser("summary", help="বিভাগভিত্তিক মোট খরচের সারসংক্ষেপ দেখুন")
    return parser

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "add":
        entry = add_expense(args.amount, args.category, args.note)
        print(f"যোগ করা হয়েছে (#{entry['id']}): {entry['amount']} - {entry['category']}")
    elif args.command == "list":
        rows = list_expenses(args.category)
        if not rows:
            print("কোনো খরচের রেকর্ড পাওয়া যায়নি।")
            return
        for r in rows:
            note_part = f" | {r['note']}" if r.get("note") else ""
            print(f"#{r['id']} | {r['created_at']} | {r['category']} | {r['amount']}{note_part}")
    elif args.command == "summary":
        summary = category_summary()
        if not summary:
            print("সারসংক্ষেপ দেখানোর মতো কোনো খরচ নেই।")
            return
        total = 0.0
        for cat, amt in summary.items():
            total += amt
            print(f"{cat}: {amt:.2f}")
        print(f"সর্বমোট খরচ: {total:.2f}")

if __name__ == "__main__":
    main()
