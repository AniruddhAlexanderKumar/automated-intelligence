"""Synthetic documents with known ground truth. All names and numbers are fictitious.

Development layouts: classic, two_column, gst_split, scan.  (Used while writing the extractor.)
"""
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SUPPLIERS = ["Sahyadri Supplies Pvt Ltd", "Deccan Office Mart", "Konkan Logistics LLP", "Western Ghats Traders",
             "Indrayani Components Ltd"]
CUSTOMERS = ["Mulshi Traders", "Paud Road Retail", "Hinjawadi Tech Stores", "Lavasa Distributors"]
ITEMS = [("A4 Paper Ream", "250.00"), ("Toner Cartridge", "1850.00"), ("Packing Tape Roll", "45.50"),
         ("Corrugated Box Large", "62.00"), ("Barcode Label Pack", "310.00"), ("Pallet Wrap Film", "540.00")]
W, H = A4


def fmt(v: Decimal) -> str:
    return f"{v:,.2f}"


def record(seed: int) -> dict:
    r = random.Random(seed)
    items = []
    for desc, price in r.sample(ITEMS, r.randint(2, 4)):
        qty = r.randint(1, 20)
        items.append({"description": desc, "quantity": str(qty), "unit_price": price,
                      "line_total": f"{Decimal(price) * qty:.2f}"})
    subtotal = sum(Decimal(i["line_total"]) for i in items)
    tax = (subtotal * Decimal("0.18")).quantize(Decimal("0.01"))
    day = date(2026, 11, 1) + timedelta(days=r.randint(0, 45))
    return {"invoice_number": f"INV-2026-{1000 + seed}", "invoice_date": day.isoformat(),
            "due_date": (day + timedelta(days=30)).isoformat(), "supplier_name": r.choice(SUPPLIERS),
            "supplier_address": f"{r.randint(2, 90)} MIDC Road, Pune 411057", "customer_name": r.choice(CUSTOMERS),
            "currency": "INR", "subtotal": f"{subtotal:.2f}", "tax": f"{tax:.2f}", "total": f"{subtotal + tax:.2f}",
            "payment_terms": "Net 30", "line_items": items}


def dmy(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d-%m-%Y")


def table(c, rows, xs, y, grid=True, step=18):
    for n, row in enumerate(rows):
        c.setFont("Helvetica-Bold" if n == 0 else "Helvetica", 9)
        for i, value in enumerate(row):
            c.drawString(xs[i] + 4, y - n * step + 5, value)
        if grid:
            for i in range(len(row)):
                c.rect(xs[i], y - n * step, xs[i + 1] - xs[i], step)
    return y - len(rows) * step


def item_rows(d):
    return [["Description", "Qty", "Unit Price", "Amount"]] + [
        [i["description"], i["quantity"], fmt(Decimal(i["unit_price"])), fmt(Decimal(i["line_total"]))]
        for i in d["line_items"]]


def classic(c, d):
    c.setFont("Helvetica-Bold", 18)
    c.drawCentredString(W / 2, H - 60, "TAX INVOICE")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(60, H - 95, d["supplier_name"])
    c.setFont("Helvetica", 9)
    c.drawString(60, H - 110, d["supplier_address"])
    y = H - 140
    for label, value in (("Invoice No", d["invoice_number"]), ("Invoice Date", d.get("invoice_date") and dmy(d["invoice_date"])),
                         ("Due Date", dmy(d["due_date"])), ("Payment Terms", d["payment_terms"])):
        if value:
            c.drawString(60, y, f"{label}: {value}")
            y -= 13
    c.drawString(60, y - 15, "Bill To:")
    c.drawString(60, y - 29, d["customer_name"])
    y = table(c, item_rows(d), [60, 280, 340, 430, 530], y - 65)
    y -= 20
    for label, key in (("Subtotal", "subtotal"), ("GST (18%)", "tax"), ("Total", "total")):
        c.drawString(60, y, f"{label}: INR {fmt(Decimal(d[key]))}")
        y -= 14


def two_column(c, d):
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, H - 60, d["supplier_name"])
    c.setFont("Helvetica", 9)
    c.drawString(50, H - 76, d["supplier_address"])
    c.setFont("Helvetica-Bold", 20)
    c.drawString(400, H - 60, "INVOICE")
    c.setFont("Helvetica", 9)
    for n, (label, value) in enumerate((("Invoice Number", d["invoice_number"]),
                                        ("Date", date.fromisoformat(d["invoice_date"]).strftime("%d %b %Y")),
                                        ("Due Date", date.fromisoformat(d["due_date"]).strftime("%d %b %Y")),
                                        ("Terms", d["payment_terms"]))):
        c.drawString(350, H - 100 - n * 15, label)
        c.drawString(460, H - 100 - n * 15, value)
    c.drawString(50, H - 140, "Billed To")
    c.drawString(50, H - 155, d["customer_name"])
    y = table(c, item_rows(d), [50, 270, 330, 440, 545], H - 220)
    y -= 25
    for label, key in (("Sub Total", "subtotal"), ("IGST 18%", "tax"), ("Grand Total", "total")):
        c.drawString(360, y, label)
        c.drawRightString(540, y, "Rs. " + fmt(Decimal(d[key])))
        y -= 16


def gst_split(c, d):
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, H - 50, d["supplier_name"])
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 65, d["supplier_address"])
    c.drawString(40, H - 78, "GSTIN: 27ABCDE1234F1Z5")
    c.drawString(250, H - 110, "TAX INVOICE")
    c.drawString(40, H - 135, f"Bill No. {d['invoice_number']}")
    c.drawString(380, H - 135, f"Dated: {d['invoice_date'] and dmy(d['invoice_date']).replace('-', '/')}")
    c.drawString(40, H - 160, f"Buyer: {d['customer_name']}")
    rows = [["Particulars", "Quantity", "Rate", "Amount"]] + item_rows(d)[1:]
    y = table(c, rows, [40, 280, 350, 450, 550], H - 200, grid=False)
    half = (Decimal(d["tax"]) / 2).quantize(Decimal("0.01"))
    y -= 10
    for label, value in (("Taxable Value", Decimal(d["subtotal"])), ("CGST @ 9%", half), ("SGST @ 9%", Decimal(d["tax"]) - half),
                         ("Total Amount Due", Decimal(d["total"]))):
        c.drawString(350, y, label)
        c.drawRightString(540, y, fmt(value))
        y -= 15
    c.drawString(40, y - 20, "All amounts in INR. Payment due within 30 days.")
    c.drawString(40, y - 34, f"Due Date: {dmy(d['due_date'])}")
    c.drawString(40, y - 48, f"Payment Terms: {d['payment_terms']}")


def render(path: Path, layout, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    layout(c, data)
    c.save()
    return path


def scan(pdf_path: Path, out: Path, scale: float = 1.6) -> Path:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    pdf[0].render(scale=scale).to_pil().convert("L").rotate(0.4, fillcolor=255).save(out)
    pdf.close()
    return out


def receipt(path: Path) -> tuple[Path, dict]:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=(300, 420), invariant=1)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(60, 390, "Paud Fresh Mart")
    c.setFont("Helvetica", 9)
    for n, text in enumerate(["CASH RECEIPT", "Date: 14/12/2026", "Milk 1L   2 x 62.00   124.00", "Brown Bread   55.00",
                              "Filter Coffee 200g   240.00", "GST (5%)   20.95", "TOTAL   Rs. 439.95", "Paid by UPI"]):
        c.drawString(30, 365 - n * 18, text)
    c.save()
    return path, {"merchant": "Paud Fresh Mart", "date": "2026-12-14", "currency": "INR", "total": "439.95",
                  "tax": "20.95", "payment_method": "UPI"}


def purchase_order(path: Path, d: dict, number: str = "PO-7781") -> tuple[Path, dict]:
    def layout(c, data):
        c.setFont("Helvetica-Bold", 16)
        c.drawString(60, H - 60, "PURCHASE ORDER")
        c.setFont("Helvetica", 9)
        for n, text in enumerate([f"PO Number: {number}", f"PO Date: {dmy(data['invoice_date'])}",
                                  f"Supplier: {data['supplier_name']}", f"Buyer: {data['customer_name']}",
                                  f"Delivery Date: {dmy(data['due_date'])}"]):
            c.drawString(60, H - 90 - n * 14, text)
        y = table(c, item_rows(data), [60, 280, 340, 430, 530], H - 200)
        for n, (label, key) in enumerate((("Subtotal", "subtotal"), ("GST (18%)", "tax"), ("Order Total", "total"))):
            c.drawString(60, y - 20 - n * 14, f"{label}: INR {fmt(Decimal(data[key]))}")

    return render(path, layout, d), {"po_number": number, "po_date": d["invoice_date"], "supplier_name": d["supplier_name"],
                                     "buyer_name": d["customer_name"], "delivery_date": d["due_date"],
                                     "subtotal": d["subtotal"], "tax": d["tax"], "total": d["total"], "currency": "INR"}


DEV_LAYOUTS = {"classic": classic, "two_column": two_column, "gst_split": gst_split}
