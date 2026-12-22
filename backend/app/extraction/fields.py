"""Deterministic, explainable field extraction from the Docling IR.

No probabilities are invented: each value records *how* it was found, and values found by
positional guesswork are marked for review.
"""
import re
from decimal import Decimal

from .values import DATE_RE, detect_currency, last_amount, money, parse_amount, parse_date

FIELDS = {
    "invoice": ["invoice_number", "invoice_date", "due_date", "po_number", "supplier_name", "supplier_address",
                "customer_name", "currency", "subtotal", "tax", "total", "payment_terms"],
    "receipt": ["merchant", "date", "currency", "total", "tax", "payment_method"],
    "purchase_order": ["po_number", "po_date", "supplier_name", "buyer_name", "currency", "subtotal", "tax",
                       "total", "delivery_date"],
    "quotation": ["quote_number", "quote_date", "valid_until", "supplier_name", "customer_name", "currency",
                  "subtotal", "tax", "total"],
    "delivery_note": ["delivery_note_number", "delivery_date", "po_number", "supplier_name", "customer_name"],
}
FIELDS["unknown"] = FIELDS["invoice"]
MANDATORY = {
    "invoice": ["invoice_number", "invoice_date", "supplier_name", "total"],
    "receipt": ["merchant", "date", "total"],
    "purchase_order": ["po_number", "supplier_name", "total"],
    "quotation": ["quote_number", "supplier_name", "total"],
    "delivery_note": ["delivery_note_number", "supplier_name"],
    "unknown": ["supplier_name", "total"],
}
AMOUNT_FIELDS = {"subtotal", "tax", "total"}
DATE_FIELDS = {"invoice_date", "due_date", "date", "po_date", "delivery_date", "quote_date", "valid_until"}

TITLES = [
    ("purchase_order", r"\bpurchase\s+order\b"),
    ("delivery_note", r"\bdelivery\s+(note|challan)\b|\bpacking\s+slip\b"),
    ("quotation", r"\bquotation\b|\bestimate\b|\bpro[\s-]?forma\b|^quote$"),
    ("receipt", r"\breceipt\b|\bcash\s+memo\b"),
    ("invoice", r"\binvoice\b|\bbill\s*of\s*supply\b"),
]
LABELS = {
    "invoice_number": [r"(?:tax\s+)?invoice\s*(?:no\.?|number|#|num\b)", r"bill\s*(?:no\.?|number|#)", r"inv\.?\s*(?:no\.?|#)", r"(?:ref(?:erence)?|document|voucher)\s*(?:no\.?|number|#)", r"^(?:tax\s+)?invoice"],
    "invoice_date": [r"invoice\s+date", r"date\s+of\s+(?:issue|invoice)", r"bill(?:ing)?\s+date", r"issue\s+date", r"dated", r"issued(?:\s+on)?", r"(?<![a-z] )date"],
    "due_date": [r"(?:payment\s+)?due\s+(?:date|by|on)", r"pay\s+by", r"payment\s+due", r"settlement\s+date", r"(?<![a-z] )due"],
    "po_number": [r"(?:purchase\s+order|p\.?\s?o\.?)\s*(?:no\.?|number|#|ref(?:erence)?\.?|id)", r"order\s*(?:no\.?|number|#|ref)"],
    "payment_terms": [r"(?:payment\s+)?terms(?:\s+of\s+payment)?"],
    "date": [r"(?:receipt|bill|txn|transaction)?\s*date", r"^dt"],
    "po_date": [r"(?:po|order|purchase|issue)\s+date", r"raised\s+on", r"(?<![a-z] )date"],
    "delivery_date": [r"(?:expected\s+)?delivery\s+(?:date|by)", r"expected\s+delivery", r"ship\s+date", r"deliver\s+by", r"dispatch\s+date", r"(?:required|needed)\s+by"],
    "quote_number": [r"(?:quotation|quote|estimate|pro[\s-]?forma)\s*(?:no\.?|number|#|ref\.?)"],
    "quote_date": [r"(?:quotation|quote|estimate)\s+date", r"(?<![a-z] )date"],
    "valid_until": [r"valid\s+(?:until|till|upto|up\s+to)"],
    "delivery_note_number": [r"(?:delivery\s+(?:note|challan)|challan|packing\s+slip|dn)\s*(?:no\.?|number|#)"],
}
PARTY_LABELS = {
    "supplier": r"supplier|vendor|seller|sold\s+by|from",
    "customer": r"bill(?:ed)?\s+to|invoice\s+to|customer(?:\s+name)?|client|sold\s+to|deliver(?:ed)?\s+to|ship\s+to|quote(?:d)?\s+(?:to|for)|prepared\s+for|buyer|invoiced\s+to|consignee|account\s+name|to(?=\s*:)|m/s\.?",
    "buyer": r"buyer|ordered\s+by|bill\s+to|ship\s+to|deliver\s+to|consignee|company(?=\s*:)",
}
ANY_LABEL = re.compile(r"(?i)^\s*(?:" + "|".join(PARTY_LABELS.values()) + r"|" + "|".join(
    p for patterns in LABELS.values() for p in patterns) + r"|gstin|phone|tel|e-?mail|subtotal|total)\b")
COLUMNS = [
    ("line_total", r"amount|line\s*total|^total|value|net|extended|^sum$"),
    ("unit_price", r"unit\s*(price|cost|rate)|price|rate|cost|^each$"),
    ("quantity", r"qty|quantity|units?\b|nos\b|hours|pieces"),
    ("description", r"desc|item|particular|product|goods|service|details|material|article"),
]


def rows_of(lines: list[dict]) -> list[list[dict]]:
    """Group positioned text lines into visual rows, left to right."""
    rows: list[list[dict]] = []
    for line in sorted(lines, key=lambda c: ((c["bbox"][1] + c["bbox"][3]) / 2, c["bbox"][0])):
        mid = (line["bbox"][1] + line["bbox"][3]) / 2
        if rows:
            top = min(c["bbox"][1] for c in rows[-1])
            bottom = max(c["bbox"][3] for c in rows[-1])
            if top <= mid <= bottom:
                rows[-1].append(line)
                continue
        rows.append([line])
    return [sorted(r, key=lambda c: c["bbox"][0]) for r in rows]


class Doc:
    def __init__(self, ir: dict):
        self.ir = ir
        self.lines = [dict(c, page=n) for n, p in enumerate(ir["pages"]) for c in p["lines"]]
        self.rows = []
        for n, page in enumerate(ir["pages"]):
            self.rows += [[dict(c, page=n) for c in row] for row in rows_of(page["lines"])]
        self.text = "\n".join("  ".join(c["text"] for c in row) for row in self.rows)

    def right_of(self, cell):
        for row in self.rows:
            if row[0]["page"] != cell["page"]:
                continue
            for i, c in enumerate(row):
                if c is not None and c["bbox"] == cell["bbox"] and c["text"] == cell["text"]:
                    return row[i + 1] if i + 1 < len(row) else None
        return None

    def below(self, cell):
        l, _, r, b = cell["bbox"]
        height = cell["bbox"][3] - cell["bbox"][1]
        middle = (cell["bbox"][1] + cell["bbox"][3]) / 2
        found = [c for c in self.lines if c["page"] == cell["page"] and middle < c["bbox"][1] + 2 and (c["bbox"][1] + c["bbox"][3]) / 2 > b and c["bbox"][1] <= b + height * 2.2
                 and c["bbox"][0] < r + 5 and c["bbox"][2] > l - 5 and c is not cell]
        return min(found, key=lambda c: c["bbox"][1]) if found else None

    def labelled(self, patterns: list[str], accept):
        """Find 'Label: value' inline, then to the right of the label, then below it."""
        for pattern in patterns:
            regex = re.compile(rf"(?i)(?:^|\b){pattern}(?![A-Za-z])\s*[:\-#.]*\s*")
            for cell in self.lines:
                match = regex.search(cell["text"])
                if not match:
                    continue
                rest = cell["text"][match.end():].strip()
                if rest:
                    value = accept(rest)
                    if value:
                        return value, cell, "label"
                    continue
                for neighbour in (self.right_of(cell), self.below(cell)):
                    if neighbour:
                        value = accept(neighbour["text"].lstrip(":# ").strip())
                        if value:
                            return value, neighbour, "label"
        return None


def _identifier(text: str):
    token = text.split()[0].strip(".,;:") if text.split() else ""
    if token and re.search(r"\d", token) and not DATE_RE.fullmatch(token) and re.fullmatch(r"[A-Za-z0-9#\-/_.]{1,40}", token):
        return token.lstrip("#")
    return None


def classify(doc: Doc) -> str:
    top = sorted(doc.lines, key=lambda c: (c["page"], c["bbox"][1]))[:12]
    for kind, pattern in TITLES:  # short heading-like lines first
        if any(len(c["text"]) < 40 and re.search(pattern, c["text"], re.I) and ":" not in c["text"] for c in top):
            return kind
    for kind, pattern in TITLES[::-1]:
        if re.search(pattern, doc.text, re.I | re.M):
            return kind
    return "unknown"


def _party(doc: Doc, pattern: str):
    regex = re.compile(rf"(?i)^\s*(?:{pattern})\b\s*(?:name)?\s*([:\-])?\s*")
    for cell in sorted(doc.lines, key=lambda c: (c["page"], c["bbox"][1])):
        match = regex.match(cell["text"])
        if not match:
            continue
        rest = cell["text"][match.end():].strip()
        if rest and match.group(1):
            return rest, cell, "label"
        if not rest:
            nxt = doc.below(cell) or doc.right_of(cell)
            if nxt and not ANY_LABEL.match(nxt["text"]):
                return nxt["text"].strip(), nxt, "label"
    return None


def _letterhead(doc: Doc):
    """Top-most line that looks like a business name. A guess, so marked 'heuristic'."""
    first = [c for c in doc.lines if c["page"] == 0]
    for cell in sorted(first, key=lambda c: (c["bbox"][1], c["bbox"][0])):
        text = cell["text"].strip()
        if len(text) < 3 or len(text) > 80 or ANY_LABEL.match(text) or ":" in text or DATE_RE.search(text):
            continue
        if any(re.search(p, text, re.I) for _, p in TITLES) or re.fullmatch(r"[\W\d]+", text):
            continue
        if re.match(r"(?i)^(original|duplicate|page)\b", text) or re.fullmatch(r"(?i)(purchase|order|tax|bill)|.*#.*|[A-Z]{1,5}-\d+", text):
            continue
        # OCR can split a heading into several boxes on one line; join the close neighbours.
        height = cell["bbox"][3] - cell["bbox"][1]
        right = doc.right_of(cell)
        if cell.get("ocr") and right and right["bbox"][0] - cell["bbox"][2] < height * 0.5:
            text = f"{text} {right['text'].strip()}"
        return text, cell, "heuristic"
    return None


def _address(doc: Doc, name_cell: dict) -> str | None:
    parts, cell = [], name_cell
    for _ in range(3):
        cell = doc.below(cell)
        if not cell or ANY_LABEL.match(cell["text"]) or DATE_RE.search(cell["text"]):
            break
        if any(re.search(p, cell["text"], re.I) for _, p in TITLES) or re.search(r"(?i)gstin", cell["text"]):
            break
        parts.append(cell["text"])
    if not parts or not re.search(r"\d|,", " ".join(parts)):
        return None
    return ", ".join(parts)


def _totals(doc: Doc, kind_of_doc: str = "invoice") -> dict:
    found: dict = {}
    taxes: list[tuple[Decimal, str, dict]] = []
    ranked: list[tuple[int, Decimal, dict]] = []
    rate = None
    for row in doc.rows:
        for i, cell in enumerate(row):
            text = cell["text"]
            low = text.lower()
            if re.search(r"gstin|tax\s+invoice|invoice\s*(no|number|date|#)|hsn|tax\s+id|vat\s+(no|reg)", low):
                continue
            kind = None
            if kind_of_doc == "receipt" and re.match(r"\s*(net\s+amount|bill\s+amount)\b", low):
                kind, rank = "total", 0
            elif re.match(r"\s*(sub[\s\-]?total|taxable\s*(value|amount)|net\s+amount|total\s+before\s+tax)", low):
                kind = "subtotal"
            elif re.match(r"\s*(?:add\s*:?\s*)?(c?gst|sgst|igst|utgst|vat|sales\s+tax|service\s+tax|total\s+tax|tax)\b", low):
                kind = "tax"
            elif m := re.match(r"\s*(grand\s+total|total\s+(amount\s+)?(due|payable)|amount\s+(due|payable)|balance\s+due"
                               r"|net\s+payable|invoice\s+total|order\s+total|po\s+total|total\s+(amount|value)|total)\b", low):
                kind = "total"
                rank = 0 if m.group(1) != "total" else 1
            if not kind:
                continue
            value_cell = cell
            value = last_amount(text)
            if value is None:
                for other in row[i + 1:]:
                    value = last_amount(other["text"])
                    if value is not None:
                        value_cell = other
                        break
            if value is None:
                continue
            if kind == "subtotal":
                found.setdefault("subtotal", (value, value_cell, "label"))
            elif kind == "tax":
                pct = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
                taxes.append((value, re.split(r"[\s(:@]", low.strip())[0], value_cell))
                if pct:
                    rate = (rate or Decimal(0)) + Decimal(pct.group(1))
            else:
                ranked.append((rank, value, value_cell))
    if taxes:
        parts = [t for t in taxes if t[1] not in ("total",)]
        use = parts or taxes
        found["tax"] = (sum(t[0] for t in use), use[-1][2], "label")
    if ranked:
        best = min(r[0] for r in ranked)
        _, value, cell = [r for r in ranked if r[0] == best][-1]
        found["total"] = (value, cell, "label")
    if rate is not None:
        found["_tax_rate"] = rate
    return found


def _column_map(header: list[str]) -> dict:
    mapping: dict = {}
    for name, pattern in COLUMNS:
        for i, cell in enumerate(header):
            if i not in mapping.values() and re.search(pattern, cell.strip(), re.I):
                mapping[name] = i
                break
    return mapping


def _item(row: list[str], cols: dict) -> dict | None:
    def cell(name):
        return row[cols[name]].strip() if name in cols and cols[name] < len(row) else ""

    desc = cell("description")
    numbers = {k: parse_amount(cell(k)) for k in ("quantity", "unit_price", "line_total")}
    if not desc or all(v is None for v in numbers.values()):
        return None
    if re.match(r"(?i)\s*(sub[\s\-]?total|total|grand|c?gst|sgst|igst|vat|tax|discount|round)", desc):
        return None
    qty = numbers["quantity"]
    if qty is None and (m := re.match(r"\s*(\d+(?:\.\d+)?)", cell("quantity"))):
        qty = Decimal(m.group(1))  # e.g. "10 pcs"
    return {"description": desc, "quantity": None if qty is None else f"{qty.normalize():f}",
            "unit_price": money(numbers["unit_price"]), "line_total": money(numbers["line_total"])}


def _line_items(doc: Doc) -> list[dict]:
    items: list[dict] = []
    for table in doc.ir["tables"]:
        for h, header in enumerate(table["rows"][:4]):
            cols = _column_map(header)
            if "description" in cols and len(cols) >= 2:
                items += [it for row in table["rows"][h + 1:] if (it := _item(row, cols))]
                break
    if items:
        return items
    # Fallback for borderless layouts: use header x-positions.
    header, cols = None, {}
    for row in doc.rows:
        if header is None:
            mapping = _column_map([c["text"] for c in row])
            if "description" in mapping and len(mapping) >= 3:
                header, cols = row, mapping
            continue
        if re.match(r"(?i)\s*(sub[\s\-]?total|total|grand|c?gst|sgst|vat|tax)", row[0]["text"]):
            break
        centres = [(h["bbox"][0] + h["bbox"][2]) / 2 for h in header]
        values = [""] * len(header)
        for c in row:
            mid = (c["bbox"][0] + c["bbox"][2]) / 2
            i = min(range(len(centres)), key=lambda k: abs(centres[k] - mid))
            values[i] = f"{values[i]} {c['text']}".strip()
        if it := _item(values, cols):
            items.append(it)
    return items


def _receipt_items(doc: Doc) -> list[dict]:
    items = []
    for row in doc.rows:
        text = "  ".join(c["text"] for c in row)
        if re.match(r"(?i)\s*(sub[\s\-]?total|total|grand|net\s+(amount|payable)|bill\s+amount|amount\s+paid|you\s+pay)", text):
            break
        m = re.match(r"^(.*?[A-Za-z].*?)(?:\s*(\d+)\s*[xX×@]\s*([\d,]+\.\d{2})\s*|\s+)(?:Rs\.?|₹|INR)?\s*([\d,]+\.\d{2})$", text)
        if m and not re.search(r"(?i)date|time|gst|tax\b|vat\b|cash|card|change|tel\b|phone", m.group(1)):
            items.append({"description": m.group(1).strip(), "quantity": m.group(2),
                          "unit_price": money(parse_amount(m.group(3))), "line_total": money(parse_amount(m.group(4)))})
    return items


def extract(ir: dict, doc_type: str | None = None) -> dict:
    doc = Doc(ir)
    kind = doc_type or classify(doc)
    wanted = FIELDS[kind]
    fields = {name: None for name in wanted}
    meta: dict = {}

    def put(name, value, cell=None, source="label", **extra):
        if name in fields and value not in (None, ""):
            fields[name] = value
            meta[name] = {"source": source, **extra}
            if cell:
                meta[name]["page"] = cell.get("page", 0)
                if cell.get("ocr"):
                    meta[name]["ocr_confidence"] = round(cell["conf"], 3)

    for name in wanted:
        if name in DATE_FIELDS:
            def accept(text):
                iso, ambiguous = parse_date(text)
                m = DATE_RE.search(text)
                return (iso, ambiguous) if iso and m.start() <= 3 else None
            if hit := doc.labelled(LABELS[name], accept):
                put(name, hit[0][0], hit[1], hit[2], **({"ambiguous": True} if hit[0][1] else {}))
        elif name.endswith("_number"):
            if hit := doc.labelled(LABELS[name], _identifier):
                put(name, *hit)
        elif name == "payment_terms":
            if hit := doc.labelled(LABELS[name], lambda t: t if len(t) < 80 else None):
                put(name, re.sub(r"(?i)^(net)(?=\d)", r"\1 ", hit[0]), hit[1], hit[2])

    totals = _totals(doc, kind)
    for name in AMOUNT_FIELDS & set(wanted):
        if name in totals:
            value, cell, source = totals[name]
            put(name, money(value), cell, source)
    if "_tax_rate" in totals:
        meta["_tax_rate"] = str(totals["_tax_rate"])
    if "currency" in fields:
        if code := detect_currency(doc.text):
            put("currency", code, source="symbol")
        elif re.search(r"\b(GSTIN|CGST|SGST|IGST)\b", doc.text):
            put("currency", "INR", source="heuristic")

    supplier_key = "merchant" if kind == "receipt" else "supplier_name"
    hit = None
    if kind == "purchase_order":
        hit = _party(doc, PARTY_LABELS["supplier"] + r"|order\s+to|to|m/s\.?")
    elif kind != "receipt":
        hit = _party(doc, PARTY_LABELS["supplier"])
    letterhead = _letterhead(doc)
    if not hit and kind != "purchase_order":  # a PO's letterhead is the buyer, not the supplier
        hit = letterhead
    if hit:
        put(supplier_key, *hit)
        if "supplier_address" in fields:
            put("supplier_address", _address(doc, hit[1]), hit[1], "heuristic")
    if "customer_name" in fields and (party := _party(doc, PARTY_LABELS["customer"])):
        put("customer_name", *party)
    if "buyer_name" in fields:
        if party := (_party(doc, PARTY_LABELS["buyer"]) or letterhead):
            put("buyer_name", *party)
    if "payment_method" in fields:
        if m := re.search(r"(?i)\b(UPI|cash|credit\s+card|debit\s+card|card|visa|mastercard|net\s?banking|cheque)\b",
                          re.sub(r"(?i)cash\s+(memo|receipt)", "", doc.text)):
            put("payment_method", m.group(1).upper() if m.group(1).lower() == "upi" else m.group(1).title(),
                source="keyword")

    items = _line_items(doc)
    if not items and kind == "receipt":
        items = _receipt_items(doc)
    return {"doc_type": kind, "fields": fields, "line_items": items, "meta": meta, "text": doc.text}
