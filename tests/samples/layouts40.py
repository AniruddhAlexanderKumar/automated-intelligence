"""40 synthetic layouts (20 invoice, 10 receipt, 10 purchase order) built from a layout spec.

Split is fixed by index: even = "tune" (errors may be inspected and rules changed), odd = "holdout"
(only aggregate scores are read). Each label pool is indexed by layout number, so most holdout label
wordings never occur in the tuning half. A truth value of None means the document does not print it.
"""
from datetime import date
from decimal import Decimal

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tests.samples import generate as g

W, H = A4
INV_NO = ["Invoice No", "Invoice #", "Ref No", "Invoice Reference", "Document No", "Inv. No.", "Bill Number",
          "Invoice ID", "Voucher No", "Tax Invoice No"]
INV_DATE = ["Invoice Date", "Date of Issue", "Billing Date", "Date", "Issued On", "Bill Date", "Dated",
            "Document Date", "Issue Date", "Raised On"]
DUE = ["Due Date", "Payment Due", "Pay By", "Payable By", "Due On", "Please Pay Before", "Payment Due Date",
       "Due", "Settlement Date", "Last Date of Payment"]
TERMS = ["Payment Terms", "Terms", "Terms of Payment", "Credit Terms", "Payment Condition"]
CUSTOMER = ["Bill To", "Billed To", "Customer", "Invoice To", "Client", "Sold To", "To", "Buyer",
            "Account Name", "Consignee"]
SUBTOTAL = ["Subtotal", "Sub Total", "Sub-total", "Taxable Value", "Net Amount", "Amount before Tax",
            "Total before Tax", "Items Total", "Taxable Amount", "Net Total"]
TAX = ["GST (18%)", "IGST 18%", "Tax (18%)", "VAT (18%)", "Sales Tax", "GST @ 18%", "Tax Amount", "VAT",
       "Total Tax", "Service Tax"]
TOTAL = ["Total", "Grand Total", "Total Due", "Amount Payable", "Invoice Total", "Balance Due", "Net Payable",
         "Total Amount", "Amount Due", "Total Payable"]
COLS = [("Description", "Qty", "Unit Price", "Amount"), ("Item", "Quantity", "Rate", "Total"),
        ("Particulars", "Qty", "Rate", "Value"), ("Product", "Nos", "Price", "Line Total"),
        ("Details", "Units", "Unit Cost", "Amount"), ("Service", "Hours", "Unit Rate", "Net Amount"),
        ("Goods", "Qty", "Price", "Amount"), ("Material", "Quantity", "Cost", "Value"),
        ("Item Description", "Qty.", "Price Each", "Extended"), ("Article", "Pieces", "Each", "Sum")]
CURRENCIES = ["INR", "USD", "EUR", "GBP", "INR", "AED", "INR", "SGD", "USD", "INR"]
DATE_STYLES = ["%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%Y-%m-%d", "%B %d, %Y", "%d-%b-%Y", "%d.%m.%Y", "%d %B %Y"]
PO_NO = ["PO Number", "PO No", "Purchase Order No", "Order Number", "P.O. #", "PO Ref", "Order Ref",
         "Purchase Order #", "PO ID", "Order No"]
PO_DATE = ["PO Date", "Order Date", "Date", "Date of Order", "Raised On", "Issued On", "Purchase Date",
           "Dated", "Issue Date", "Created"]
PO_SUP = ["Supplier", "Vendor", "To", "Seller", "Order To", "Vendor Name", "Supplier Name", "Issued To",
          "M/s", "Source"]
PO_BUY = ["Buyer", "Ordered By", "Bill To", "Ship To", "Deliver To", "Purchaser", "Requested By", "Company",
          "Invoice To", "Consignee"]
DELIVER = ["Delivery Date", "Deliver By", "Expected Delivery", "Dispatch Date", "Required By", "Delivery Due",
           "Ship Date", "Expected Delivery Date", "Needed By", "Delivery Deadline"]
MERCHANTS = ["Paud Fresh Mart", "Ghotawade Medicals", "Lonavala Fuel Point", "Cafe Temghar", "Pirangut Hardware",
             "Mulshi Book Depot", "Tamhini Dhaba", "Bavdhan Electricals", "Sus Road Bakery", "Kothrud Stationers"]


def money(currency, value, i):
    n = g.fmt(Decimal(value))
    if i % 3 == 0:
        return f"{currency} {n}"
    symbol = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "Rs. "}.get(currency)
    return f"{symbol}{n}" if symbol else f"{currency} {n}"


def when(iso, style):
    return date.fromisoformat(iso).strftime(style)


def lay_fields(c, pairs, style, y):
    if style == 0:  # "Label: value" stacked left
        for n, (k, v) in enumerate(pairs):
            c.drawString(50, y - n * 14, f"{k}: {v}")
    elif style == 1:  # two aligned columns on the right
        for n, (k, v) in enumerate(pairs):
            c.drawString(330, y - n * 14, k)
            c.drawString(460, y - n * 14, v)
    elif style == 2:  # label above value, across the page
        for n, (k, v) in enumerate(pairs):
            x, row = 50 + (n % 3) * 170, n // 3
            c.drawString(x, y - row * 34, k)
            c.drawString(x, y - row * 34 - 13, v)
        return y - ((len(pairs) - 1) // 3 + 1) * 34
    else:  # right-hand "Label : value"
        for n, (k, v) in enumerate(pairs):
            c.drawRightString(545, y - n * 14, f"{k} : {v}")
    return y - len(pairs) * 14


def draw_table(c, header, items, y, currency, variant):
    serial = variant % 4 == 1
    head = (["S.No"] if serial else []) + list(header)
    xs = [50, 85, 280, 350, 450, 545] if serial else [50, 280, 345, 445, 545]
    rows = [([str(n + 1)] if serial else []) + [it["description"], it["quantity"], g.fmt(Decimal(it["unit_price"])),
                                                 g.fmt(Decimal(it["line_total"]))] for n, it in enumerate(items)]
    grid = variant % 3 != 2
    while True:
        room = max(1, int((y - 60) // 18) - 1)
        y = g.table(c, [head] + rows[:room], xs, y, grid=grid)
        rows = rows[room:]
        if not rows:
            return y
        c.showPage()
        y = H - 60


def draw_totals(c, lines, y, variant):
    if y < 120:
        c.showPage()
        y = H - 40
    c.setFont("Helvetica", 9)
    for n, (k, v) in enumerate(lines):
        line_y = y - 22 - n * 15
        if variant % 3 == 0:
            c.drawString(50, line_y, f"{k}: {v}")
        elif variant % 3 == 1:
            c.drawString(350, line_y, k)
            c.drawRightString(545, line_y, v)
        else:
            c.drawString(300, line_y, k)
            c.drawString(450, line_y, v)


def record(seed, i):
    d = g.record(seed)
    if i % 7 == 3:  # multi-page
        items = []
        for n in range(48):
            desc, price = g.ITEMS[n % len(g.ITEMS)]
            qty = 1 + (n * 7) % 9
            items.append({"description": f"{desc} lot {n + 1}", "quantity": str(qty), "unit_price": price,
                          "line_total": f"{Decimal(price) * qty:.2f}"})
        sub = sum(Decimal(x["line_total"]) for x in items)
        tax = (sub * Decimal("0.18")).quantize(Decimal("0.01"))
        d.update(line_items=items, subtotal=f"{sub:.2f}", tax=f"{tax:.2f}", total=f"{sub + tax:.2f}")
    return d


def invoice(path, i):
    d = record(3000 + i, i)
    cur, dstyle = CURRENCIES[i % 10], DATE_STYLES[i % 8]
    has_due, has_terms = i % 6 != 4, i % 5 in (0, 1)
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    title = ["TAX INVOICE", "INVOICE", "Invoice", "BILL OF SUPPLY"][(i // 2) % 4]
    c.setFont("Helvetica-Bold", 16)
    c.drawString(*[(50, H - 50), (400, H - 50), (250, H - 40), (50, H - 40)][i % 4], title)
    top = H - 75
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, top, d["supplier_name"])
    c.setFont("Helvetica", 9)
    c.drawString(50, top - 15, d["supplier_address"])
    pairs = [(INV_NO[i % 10], d["invoice_number"]), (INV_DATE[(i + 2) % 10], when(d["invoice_date"], dstyle))]
    if has_due:
        pairs.append((DUE[(i + 4) % 10], when(d["due_date"], dstyle)))
    if has_terms:
        pairs.append((TERMS[i % 5], "Net 30"))
    y = lay_fields(c, pairs, (i // 2) % 4, top - 45)
    label = CUSTOMER[(i + 6) % 10]
    if i % 4 < 2:
        c.drawString(50, y - 14, f"{label}:")
        c.drawString(50, y - 28, d["customer_name"])
        y -= 28
    else:
        c.drawString(50, y - 14, f"{label}: {d['customer_name']}")
        y -= 14
    y = draw_table(c, COLS[(i + i // 10) % 10], d["line_items"], y - 35, cur, i)
    draw_totals(c, [(SUBTOTAL[i % 10], money(cur, d["subtotal"], i)), (TAX[(i + 3) % 10], money(cur, d["tax"], i)),
                    (TOTAL[(i + 5) % 10], money(cur, d["total"], i))], y, i // 2)
    c.save()
    truth = {k: d[k] for k in ("invoice_number", "invoice_date", "supplier_name", "supplier_address",
                               "customer_name", "subtotal", "tax", "total", "line_items")}
    truth.update(currency=cur, due_date=d["due_date"] if has_due else None,
                 payment_terms="Net 30" if has_terms else None)
    return truth


def receipt(path, i):
    d = g.record(4000 + i)
    cur = ["INR", "INR", "INR", "USD", "INR", "INR", "GBP", "INR", "EUR", "INR"][i]
    merchant, day = MERCHANTS[i], d["invoice_date"]
    items = d["line_items"]
    tax_label = ["GST (18%)", "GST 18%", "Tax", "Sales Tax", "CGST+SGST", "GST", "VAT 18%", "Tax (18%)", "VAT", "IGST"][i]
    total_label = ["TOTAL", "Grand Total", "Net Amount", "Total", "Bill Amount", "Amount Paid", "TOTAL DUE",
                   "Net Payable", "Total Amount", "You Pay"][i]
    method = ["UPI", "Cash", "Card", "Visa", "UPI", "Credit Card", "Mastercard", "Cash", "Debit Card", "UPI"][i]
    pay_line = [f"Paid by {method}", f"Payment Mode: {method}", f"Tender: {method}", f"{method}", f"Paid via {method}"][i % 5]
    c = canvas.Canvas(str(path), pagesize=(300, 460), invariant=1)
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(150, 430, merchant)
    c.setFont("Helvetica", 9)
    head = [["CASH RECEIPT", "RECEIPT", "CASH MEMO", "Payment Receipt", "Sales Receipt"][i % 5],
            f"{['Date', 'Bill Date', 'Txn Date', 'DATE', 'Dt'][(i // 2) % 5]}: {when(day, DATE_STYLES[i % 8])}"]
    lines = []
    for it in items:
        if i % 3 == 0:
            lines.append(f"{it['description']}   {it['quantity']} x {g.fmt(Decimal(it['unit_price']))}   {g.fmt(Decimal(it['line_total']))}")
        else:
            lines.append(f"{it['description']}   {g.fmt(Decimal(it['line_total']))}")
    tail = [f"{tax_label}   {g.fmt(Decimal(d['tax']))}", f"{total_label}   {money(cur, d['total'], i)}", pay_line]
    for n, text in enumerate(head + lines + tail):
        c.drawString(25, 400 - n * 18, text)
    c.save()
    want = [{"description": it["description"], "line_total": it["line_total"]} for it in items]
    return {"merchant": merchant, "date": day, "currency": cur, "total": d["total"], "tax": d["tax"],
            "payment_method": method, "line_items": want}


def purchase_order(path, i):
    d = record(5000 + i, i)
    cur, dstyle = CURRENCIES[(i + 3) % 10], DATE_STYLES[(i + 1) % 8]
    number = f"PO-{8800 + i * 7}"
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(*[(50, H - 50), (380, H - 50), (230, H - 40)][i % 3], ["PURCHASE ORDER", "Purchase Order"][(i // 2) % 2])
    c.setFont("Helvetica", 9)
    pairs = [(PO_NO[i], number), (PO_DATE[(i + 2) % 10], when(d["invoice_date"], dstyle)),
             (DELIVER[(i + 4) % 10], when(d["due_date"], dstyle))]
    y = lay_fields(c, pairs, (i // 2) % 4, H - 80)
    for n, (label, name) in enumerate(((PO_SUP[i], d["supplier_name"]), (PO_BUY[(i + 3) % 10], d["customer_name"]))):
        if i % 4 < 2:
            x = 50 + n * 260
            c.drawString(x, y - 20, f"{label}:")
            c.drawString(x, y - 34, name)
        else:
            c.drawString(50, y - 20 - n * 15, f"{label}: {name}")
    y = draw_table(c, COLS[(i * 3) % 10], d["line_items"], y - 70, cur, i + 1)
    draw_totals(c, [(SUBTOTAL[(i + 2) % 10], money(cur, d["subtotal"], i)), (TAX[(i + 6) % 10], money(cur, d["tax"], i)),
                    (["Total", "Order Total", "Grand Total", "PO Total", "Total Value"][i % 5], money(cur, d["total"], i))],
                y, i)
    c.save()
    return {"po_number": number, "po_date": d["invoice_date"], "delivery_date": d["due_date"],
            "supplier_name": d["supplier_name"], "buyer_name": d["customer_name"], "currency": cur,
            "subtotal": d["subtotal"], "tax": d["tax"], "total": d["total"], "line_items": d["line_items"]}


def cases(root, half=None):
    for kind, count, make in (("invoice", 20, invoice), ("receipt", 10, receipt), ("purchase_order", 10, purchase_order)):
        for i in range(count):
            split = "tune" if i % 2 == 0 else "holdout"
            if half and split != half:
                continue
            path = root / f"{kind}-{i:02d}.pdf"
            truth = make(path, i)
            if i % 10 in (6, 7) and not (kind == "invoice" and i % 7 == 3):  # some arrive as scans
                path = g.scan(path, root / f"{kind}-{i:02d}.png")
            yield split, kind, f"{kind}-{i:02d}", path, truth
