"""Second held-out set, written after the fixes prompted by heldout.py and before ever being run.
Do not tune the extractor against it without moving it to the regression set."""
from datetime import date
from decimal import Decimal

from tests.samples import generate as g

H, W = g.H, g.W


def ledger(c, d):
    c.setFont("Helvetica-Bold", 12)
    c.drawString(45, H - 50, "BILL OF SUPPLY")
    c.setFont("Helvetica", 9)
    c.drawString(45, H - 75, d["supplier_name"].upper())
    c.drawString(45, H - 88, d["supplier_address"])
    for n, (label, value) in enumerate((("Ref No", d["invoice_number"]), ("Billing Date", g.dmy(d["invoice_date"])),
                                        ("Payable By", g.dmy(d["due_date"])))):
        c.drawString(360, H - 75 - n * 14, f"{label}: {value}")
    c.drawString(45, H - 125, "Customer Name: " + d["customer_name"])
    rows = [["Product", "Nos", "Price", "Total"]] + g.item_rows(d)[1:]
    y = g.table(c, rows, [45, 290, 350, 450, 550], H - 160)
    for n, (label, key) in enumerate((("Amount before GST", "subtotal"), ("GST", "tax"), ("Total Payable", "total"))):
        c.drawString(350, y - 22 - n * 15, label)
        c.drawRightString(548, y - 22 - n * 15, "INR " + g.fmt(Decimal(d[key])))


def letter(c, d):
    c.setFont("Helvetica", 10)
    c.drawString(72, H - 60, "From: " + d["supplier_name"])
    c.drawString(72, H - 75, d["supplier_address"])
    c.drawString(72, H - 105, "To: " + d["customer_name"])
    c.drawString(72, H - 135, "Invoice Reference " + d["invoice_number"])
    c.drawString(72, H - 150, "Invoice Date " + date.fromisoformat(d["invoice_date"]).strftime("%d-%b-%Y"))
    c.drawString(72, H - 165, "Please pay by " + date.fromisoformat(d["due_date"]).strftime("%d-%b-%Y"))
    y = g.table(c, [["Details", "Quantity", "Unit Cost", "Amount (INR)"]] + g.item_rows(d)[1:],
                [72, 280, 340, 430, 525], H - 200)
    for n, (label, key) in enumerate((("Sub-total", "subtotal"), ("GST @ 18%", "tax"), ("TOTAL DUE", "total"))):
        c.drawString(72, y - 25 - n * 15, f"{label}   {g.fmt(Decimal(d[key]))}")


def cases(root):
    for n, layout in enumerate((ledger, letter)):
        for i in range(4):
            d = g.record(700 + n * 10 + i)
            truth = dict(d)
            truth.pop("payment_terms")
            yield f"{layout.__name__}-{i}", g.render(root / f"{layout.__name__}-{i}.pdf", layout, d), truth
    for i, layout in enumerate((ledger, letter)):
        d = g.record(800 + i)
        truth = dict(d)
        truth.pop("payment_terms")
        src = g.render(root / f"h{i}.pdf", layout, d)
        yield f"scan-{layout.__name__}", g.scan(src, root / f"hscan-{i}.png"), truth
