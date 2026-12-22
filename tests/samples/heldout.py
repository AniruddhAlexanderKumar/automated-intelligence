"""Held-out layouts, written AFTER the extractor was frozen. Do not tune the extractor against
these; if you do, move them to the development set and write new ones."""
from datetime import date
from decimal import Decimal

from tests.samples import generate as g

H, W = g.H, g.W


def long_date(iso):
    return date.fromisoformat(iso).strftime("%B %d, %Y")


def saas_style(c, d):
    c.setFont("Helvetica-Bold", 22)
    c.drawString(50, H - 60, "Invoice")
    c.setFont("Helvetica", 9)
    c.drawString(50, H - 85, "Invoice #  " + d["invoice_number"])
    c.drawString(50, H - 99, "Issued  " + long_date(d["invoice_date"]))
    c.drawString(50, H - 113, "Payment Due  " + long_date(d["due_date"]))
    c.drawRightString(545, H - 60, d["supplier_name"])
    c.drawRightString(545, H - 74, d["supplier_address"])
    c.drawString(50, H - 150, "Invoiced To: " + d["customer_name"])
    rows = [["Item", "Units", "Cost", "Line Total"]] + g.item_rows(d)[1:]
    y = g.table(c, rows, [50, 300, 360, 450, 545], H - 190, grid=False)
    for n, (label, key) in enumerate((("Net Amount", "subtotal"), ("VAT (18%)", "tax"), ("Amount Due", "total"))):
        c.drawString(360, y - 20 - n * 15, label)
        c.drawRightString(545, y - 20 - n * 15, "₹" if False else "INR " + g.fmt(Decimal(d[key])))


def boxed(c, d):
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(W / 2, H - 45, d["supplier_name"])
    c.setFont("Helvetica", 9)
    c.drawCentredString(W / 2, H - 58, d["supplier_address"])
    c.drawCentredString(W / 2, H - 80, "GST INVOICE")
    g.table(c, [["Invoice No.", "Date", "Due On"],
                [d["invoice_number"], g.dmy(d["invoice_date"]), g.dmy(d["due_date"])]],
            [50, 220, 380, 545], H - 110)
    c.drawString(50, H - 165, "M/s " + d["customer_name"])
    rows = [["Sr", "Description of Goods", "Qty", "Rate", "Value"]] + [
        [str(n)] + r for n, r in enumerate(g.item_rows(d)[1:], 1)]
    y = g.table(c, rows, [50, 80, 300, 360, 450, 545], H - 195)
    rows = [["Total before Tax", g.fmt(Decimal(d["subtotal"]))], ["Add: IGST", g.fmt(Decimal(d["tax"]))],
            ["Invoice Total", g.fmt(Decimal(d["total"]))]]
    g.table(c, rows, [360, 450, 545], y - 15)
    c.drawString(50, y - 90, "Terms of Payment: " + d["payment_terms"])


def minimal_usd(c, d):
    c.setFont("Helvetica", 10)
    lines = [d["supplier_name"], d["supplier_address"], "", "INVOICE " + d["invoice_number"],
             "Date of issue: " + d["invoice_date"], "Due: " + d["due_date"], "", "Client", d["customer_name"], ""]
    for n, text in enumerate(lines):
        c.drawString(72, H - 72 - n * 15, text)
    y = g.table(c, [["Service", "Hours", "Rate", "Amount"]] + g.item_rows(d)[1:], [72, 280, 340, 430, 520], H - 240)
    for n, (label, key) in enumerate((("Subtotal", "subtotal"), ("Sales Tax", "tax"), ("Balance Due", "total"))):
        c.drawString(340, y - 25 - n * 15, f"{label}: ${g.fmt(Decimal(d[key]))}")


def cases(root):
    for n, layout in enumerate((saas_style, boxed, minimal_usd)):
        for i in range(3):
            d = g.record(500 + n * 10 + i)
            if layout is minimal_usd:
                d["currency"] = "USD"
            truth = dict(d)
            if layout is not boxed:
                truth.pop("payment_terms")
            yield f"{layout.__name__}-{i}", g.render(root / f"{layout.__name__}-{i}.pdf", layout, d), truth
    for i, layout in enumerate((saas_style, boxed)):
        d = g.record(600 + i)
        truth = dict(d)
        if layout is not boxed:
            truth.pop("payment_terms")
        src = g.render(root / f"h{i}.pdf", layout, d)
        yield f"scan-{layout.__name__}", g.scan(src, root / f"hscan-{i}.png"), truth
