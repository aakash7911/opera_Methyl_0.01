from billing import format_receipt, save_receipt_to_file
from database import (
    add_product,
    create_bill,
    get_low_stock_products,
    init_db,
    list_products,
    update_stock,
)

def seed_sample_data():
    sample = [
        ("BK-101", "मृत्यूंजय कादंबरी", "पुस्तके", 450.0, 12, 4),
        ("BK-102", "कोसला कादंबरी", "पुस्तके", 320.0, 3, 4),
        ("CR-201", "हाताने बनवलेले रंगीत कागद पॅक", "क्राफ्ट", 150.0, 20, 6),
        ("CR-202", "अॅक्रिलिक रंग सेट", "क्राफ्ट", 280.0, 4, 5),
    ]
    for args in sample:
        try:
            add_product(*args)
        except Exception:
            pass

def print_products():
    products = list_products()
    if not products:
        print("इन्व्हेंटरी रिकामी आहे.")
        return
    print("\n--- सर्व उत्पादने ---")
    for p in products:
        print(
            f"[{p['sku']}] {p['name']} ({p['category']}) | किंमत: ₹{p['price']:.2f} | "
            f"स्टॉक: {p['stock']} (किमान: {p['min_stock']})"
        )

def print_low_stock_alert():
    low = get_low_stock_products()
    if low:
        print("\n[सूचना] खालील उत्पादनांचा स्टॉक कमी झाला आहे:")
        for p in low:
            print(f"  - {p['name']} ({p['sku']}): फक्त {p['stock']} नग शिल्लक (किमान मर्यादा: {p['min_stock']})")
    else:
        print("\nसर्व उत्पादनांचा स्टॉक सुरक्षित मर्यादेत आहे.")

def run_cli():
    init_db()
    seed_sample_data()
    print_low_stock_alert()

    while True:
        print("\n=== मराठी पुस्तक व क्राफ्ट स्टोअर सिस्टम ===")
        print("1. सर्व उत्पादने पहा")
        print("2. नवीन उत्पादन जोडा")
        print("3. स्टॉक वाढवा / बदला")
        print("4. नवीन बिल तयार करा")
        print("5. कमी स्टॉक सूचना तपासा")
        print("6. बाहेर पडा")

        choice = input("पर्याय निवडा (1-6): ").strip()

        try:
            if choice == "1":
                print_products()

            elif choice == "2":
                sku = input("SKU कोड: ").strip()
                name = input("उत्पादनाचे नाव: ").strip()
                category = input("श्रेणी (उदा. पुस्तके / क्राफ्ट): ").strip()
                price = float(input("किंमत (₹): ").strip())
                stock = int(input("सुरुवातीचा स्टॉक: ").strip())
                min_stock = int(input("किमान स्टॉक मर्यादा [default 5]: ").strip() or "5")
                add_product(sku, name, category, price, stock, min_stock)
                print("उत्पादन यशस्वीरित्या जोडले गेले.")

            elif choice == "3":
                sku = input("SKU कोड: ").strip()
                delta = int(input("बदल (उदा. +10 साठी 10 किंवा -2 साठी -2): ").strip())
                new_stock = update_stock(sku, delta)
                print(f"नवीन स्टॉक: {new_stock}")
                print_low_stock_alert()

            elif choice == "4":
                customer = input("ग्राहकाचे नाव: ").strip()
                cart = []
                while True:
                    sku = input("उत्पादन SKU टाका (बिल पूर्ण करण्यासाठी 'done' लिहा): ").strip()
                    if sku.lower() == "done":
                        break
                    qty = int(input("नग संख्या: ").strip())
                    cart.append((sku, qty))

                gst_input = input("GST टक्केवारी (नसल्यास 0 दाबा): ").strip() or "0"
                gst_pct = float(gst_input)
                bill = create_bill(customer, cart)
                print("\n" + format_receipt(bill, gst_percent=gst_pct))
                saved_file = save_receipt_to_file(bill, gst_percent=gst_pct)
                print(f"बिल '{saved_file}' या फाइलमध्ये सेव्ह केले आहे.")
                print_low_stock_alert()

            elif choice == "5":
                print_low_stock_alert()

            elif choice == "6":
                print("सिस्टम बंद करत आहे. शुभ दिवस!")
                break

            else:
                print("अवैध पर्याय. कृपया 1 ते 6 दरम्यान क्रमांक निवडा.")

        except Exception as exc:
            print(f"त्रुटी: {exc}")

if __name__ == "__main__":
    run_cli()
