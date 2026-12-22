import csv
import io
import json
import zipfile
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import models as m
from .extraction.fields import AMOUNT_FIELDS
from .extraction.values import parse_amount

COLUMNS = ["filename", "doc_type", "status", "supplier_name", "supplier_address", "merchant", "customer_name",
           "buyer_name", "invoice_number", "po_number", "quote_number", "delivery_note_number", "invoice_date",
           "date", "po_date", "quote_date", "due_date", "delivery_date", "valid_until", "currency", "subtotal",
           "tax", "total", "payment_terms", "payment_method", "approved_at", "tags", "document_id"]
LINE_COLUMNS = ["document_id", "filename", "invoice_number", "supplier_name", "line", "description", "quantity",
                "unit_price", "line_total"]
NUMERIC = AMOUNT_FIELDS | {"quantity", "unit_price", "line_total", "line"}
DANGEROUS = ("=", "+", "-", "@", "\t", "\r", "\n")


def safe(value):
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(value, str) and (value.startswith(DANGEROUS) or value.lstrip().startswith(DANGEROUS[:4])):
        return "'" + value
    return value


def typed(column: str, value):
    if value is None:
        return None
    if column in NUMERIC and (number := parse_amount(str(value))) is not None:
        return number
    return safe(str(value))


def doc_row(d: m.Document, columns: list[str]) -> list:
    base = {"filename": d.filename, "doc_type": d.doc_type, "status": d.status, "document_id": d.id,
            "tags": ", ".join(d.tags), "approved_at": d.approved_at.isoformat() if d.approved_at else None}
    return [typed(c, base.get(c, d.fields.get(c))) for c in columns]


def line_rows(docs: list[m.Document]) -> list[list]:
    rows = []
    for d in docs:
        for n, item in enumerate(d.line_items, 1):
            values = {"document_id": d.id, "filename": d.filename, "line": n, **item,
                      "invoice_number": d.fields.get("invoice_number"),
                      "supplier_name": d.fields.get("supplier_name") or d.fields.get("merchant")}
            rows.append([typed(c, values.get(c)) for c in LINE_COLUMNS])
    return rows


def default_columns(docs: list[m.Document]) -> list[str]:
    used = {k for d in docs for k, v in d.fields.items() if v}
    return [c for c in COLUMNS if c in used or c in ("filename", "doc_type", "status", "approved_at", "document_id")]


def to_csv(header: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([["" if v is None else v for v in row] for row in rows])
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(docs: list[m.Document], columns: list[str]) -> bytes:
    wb = Workbook()
    for title, header, rows in (("Documents", columns, [doc_row(d, columns) for d in docs]),
                                ("Line items", LINE_COLUMNS, line_rows(docs))):
        ws = wb.active if title == "Documents" else wb.create_sheet()
        ws.title = title
        ws.append(header)
        for row in rows:
            ws.append([float(v) if isinstance(v, Decimal) else v for v in row])
        for i, name in enumerate(header, 1):
            ws.cell(1, i).font = Font(bold=True, color="FFFFFF")
            ws.cell(1, i).fill = PatternFill("solid", fgColor="1E293B")
            width = max([len(str(name))] + [len(str(r[i - 1])) for r in rows if r[i - 1] is not None])
            ws.column_dimensions[get_column_letter(i)].width = min(50, width + 3)
            if name in AMOUNT_FIELDS | {"unit_price", "line_total"}:
                for r in range(2, ws.max_row + 1):
                    ws.cell(r, i).number_format = "#,##0.00"
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build(fmt: str, docs: list[m.Document], columns: list[str], originals=None) -> bytes:
    columns = [c for c in columns if c in COLUMNS] or default_columns(docs)
    if "document_id" not in columns:  # keeps rows joinable to line items and source files
        columns.append("document_id")
    if fmt == "xlsx":
        return to_xlsx(docs, columns)
    if fmt == "csv":
        return to_csv(columns, [doc_row(d, columns) for d in docs])
    if fmt == "line_items_csv":
        return to_csv(LINE_COLUMNS, line_rows(docs))
    if fmt == "json":
        return json.dumps([{"document_id": d.id, "filename": d.filename, "doc_type": d.doc_type, "status": d.status,
                            "fields": d.fields, "line_items": d.line_items} for d in docs], indent=2).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.xlsx", to_xlsx(docs, columns))
        z.writestr("documents.csv", build("csv", docs, columns))
        z.writestr("line_items.csv", build("line_items_csv", docs, columns))
        z.writestr("data.json", build("json", docs, columns))
        for d in docs:
            if originals:
                z.writestr(f"originals/{d.id[:8]}-{d.filename}", originals(d))
    return buf.getvalue()
