"""Business checks. They flag records for a human; they never conclude fraud."""
import re
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .extraction.fields import AMOUNT_FIELDS, DATE_FIELDS, MANDATORY
from .extraction.values import parse_amount

DEFAULTS = {"amount_tolerance": "1.00", "disabled_checks": [], "extra_mandatory": {}}


def issue(code, message, field=None, severity="warning"):
    return {"code": code, "field": field, "severity": severity, "message": message}


def _norm(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def party(fields: dict) -> str:
    return fields.get("supplier_name") or fields.get("merchant") or ""


def validate(db: Session, doc: m.Document, settings: dict) -> list[dict]:
    cfg = {**DEFAULTS, **(settings or {})}
    tol = Decimal(str(cfg["amount_tolerance"]))
    f, items, out = doc.fields, doc.line_items, []
    mandatory = MANDATORY.get(doc.doc_type, []) + cfg["extra_mandatory"].get(doc.doc_type, [])
    for name in mandatory:
        if not f.get(name):
            out.append(issue("missing_field", f"Missing {name.replace('_', ' ')}", name, "error"))
    if doc.doc_type == "unknown":
        out.append(issue("unknown_type", "Document type was not recognised"))

    for name, value in f.items():
        if value and name in AMOUNT_FIELDS and parse_amount(value) is None:
            out.append(issue("bad_amount", f"{name} is not a number", name, "error"))
        if value and name in DATE_FIELDS and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            out.append(issue("bad_date", f"{name} must be YYYY-MM-DD", name, "error"))
        if doc.meta.get(name, {}).get("ambiguous"):
            out.append(issue("ambiguous_date", f"{name.replace('_', ' ').capitalize()}: day/month order is ambiguous; read as day-first", name))
        if doc.meta.get(name, {}).get("source") == "heuristic":
            out.append(issue("guessed_value", f"{name.replace('_', ' ')} was inferred from page position; please check", name))
        if (c := doc.meta.get(name, {}).get("ocr_confidence")) is not None and c < 0.85:
            out.append(issue("low_ocr_quality", f"Low scan quality around {name.replace('_', ' ')}", name))

    amounts = {k: parse_amount(f.get(k)) for k in AMOUNT_FIELDS}
    line_totals = []
    for n, it in enumerate(items, 1):
        q, p, t = (parse_amount(it.get(k)) for k in ("quantity", "unit_price", "line_total"))
        if None not in (q, p, t) and abs(q * p - t) > tol:
            out.append(issue("line_arithmetic", f"Line {n}: {q} x {p} does not equal {t}", "line_items", "error"))
        line_totals.append(t)
    if doc.doc_type == "invoice" and not items:
        out.append(issue("no_line_items", "No line items were found", "line_items"))

    sub, tax, total = amounts["subtotal"], amounts["tax"], amounts["total"]
    if items and None not in line_totals:
        summed = sum(line_totals)
        target = sub if sub is not None else (total - (tax or 0) if total is not None else None)
        if target is not None and abs(summed - target) > tol:
            label = "subtotal" if sub is not None else "total"
            out.append(issue("items_sum", f"Line items add to {summed}, but {label} implies {target}", label, "error"))
    if sub is not None and total is not None and abs(sub + (tax or 0) - total) > tol:
        out.append(issue("total_arithmetic", f"Subtotal {sub} + tax {tax or 0} does not equal total {total}", "total", "error"))
    if (rate := doc.meta.get("_tax_rate")) and sub is not None and tax is not None:
        expected = sub * Decimal(rate) / 100
        if abs(expected - tax) > tol:
            out.append(issue("tax_rate", f"Tax {tax} is inconsistent with {rate}% of {sub}", "tax", "error"))

    for early, late in (("invoice_date", "due_date"), ("po_date", "delivery_date"), ("quote_date", "valid_until")):
        if f.get(early) and f.get(late) and f[late] < f[early]:
            out.append(issue("date_conflict", f"{late.replace('_', ' ')} is before {early.replace('_', ' ')}", late, "error"))

    if doc.duplicate_of:
        out.append(issue("duplicate_file", "Identical file was uploaded before"))

    others = db.scalars(select(m.Document).where(
        m.Document.org_id == doc.org_id, m.Document.id != doc.id,
        m.Document.status.in_(["needs_review", "approved"]))).all()
    number = _norm(f.get("invoice_number"))
    for other in others:
        o = other.fields
        if doc.doc_type == "invoice" and other.doc_type == "invoice" and number and _norm(o.get("invoice_number")) == number \
                and _norm(party(o)) == _norm(party(f)):
            out.append(issue("duplicate_invoice_number", f"Invoice number already used in {other.filename}", "invoice_number", "error"))
            break
    for other in others:
        o = other.fields
        if other.doc_type == doc.doc_type and f.get("total") and o.get("total") == f.get("total") \
                and (o.get("invoice_date") or o.get("date")) == (f.get("invoice_date") or f.get("date")) \
                and _norm(party(o)) == _norm(party(f)) and not doc.duplicate_of \
                and _norm(o.get("invoice_number")) == number:
            out.append(issue("possible_duplicate", f"Same supplier, date and total as {other.filename}"))
            break

    if doc.doc_type == "invoice" and f.get("po_number"):
        po = next((o for o in others if o.doc_type == "purchase_order"
                   and _norm(o.fields.get("po_number")) == _norm(f["po_number"])), None)
        if po:
            po_total = parse_amount(po.fields.get("total"))
            if po_total is not None and total is not None and abs(po_total - total) > tol:
                out.append(issue("po_mismatch", f"Invoice total {total} differs from PO total {po_total}", "total"))
            if party(po.fields) and _norm(party(po.fields)) != _norm(party(f)):
                out.append(issue("po_mismatch", "Supplier differs from the purchase order", "supplier_name"))
            ordered = {_norm(i["description"]): i for i in po.line_items}
            for it in items:
                ref = ordered.get(_norm(it["description"]))
                if not ref:
                    out.append(issue("po_mismatch", f"'{it['description']}' is not on the purchase order", "line_items"))
                    continue
                for key in ("quantity", "unit_price"):
                    a, b = parse_amount(it.get(key)), parse_amount(ref.get(key))
                    if None not in (a, b) and a != b:
                        out.append(issue("po_mismatch", f"'{it['description']}': {key.replace('_', ' ')} {a} vs PO {b}", "line_items"))
    return [i for i in out if i["code"] not in cfg["disabled_checks"]]
