from datetime import datetime

def format_receipt(bill: dict, gst_percent: float = 0.0) -> str:
    subtotal = bill["total_amount"]
    gst_amount = round(subtotal * (gst_percent / 100.0), 2)
    grand_total = round(subtotal + gst_amount, 2)

    lines = [
        "=" * 46,
        "       अक्षर व कला स्टोअर - पावती / बिल",
        "=" * 46,
        f"बिल क्र.: {bill['bill_id']}   दिनांक: {bill['created_at']}",
        f"ग्राहकाचे नाव: {bill['customer_name']}",
        "-" * 46,
        f"{'वस्तू':<18} {'नग':>4} {'दर':>9} {'एकूण':>10}",
        "-" * 46,
    ]

    for item in bill["items"]:
        short_name = item["name"][:17]
        lines.append(
            f"{short_name:<18} {item['quantity']:>4} {item['unit_price']:>9.2f} {item['line_total']:>10.2f}"
        )

    lines.append("-" * 46)
    lines.append(f"{'उप-एकूण (Subtotal):':<34} ₹{subtotal:>9.2f}")
    if gst_percent > 0:
        lines.append(f"{f'GST ({gst_percent:.1f}%):':<34} ₹{gst_amount:>9.2f}")
    lines.append(f"{'एकूण देय रक्कम:':<34} ₹{grand_total:>9.2f}")
    lines.append("=" * 46)
    lines.append("      पुन्हा भेट दिल्याबद्दल मनःपूर्वक धन्यवाद!")
    lines.append("=" * 46)
    return "\n".join(lines)

def save_receipt_to_file(bill: dict, gst_percent: float = 0.0) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"bill_{bill['bill_id']}_{stamp}.txt"
    content = format_receipt(bill, gst_percent=gst_percent)
    with open(filename, "w", encoding="utf-8") as f:
        f.write(content)
    return filename
