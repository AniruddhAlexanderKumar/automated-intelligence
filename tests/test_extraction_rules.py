from decimal import Decimal

import pytest

from app.extraction.fields import extract
from app.extraction.values import parse_amount, parse_date


@pytest.mark.parametrize("text,value", [("1,23,456.50", "123456.50"), ("INR12,218.00", "12218.00"),
                                        ("Rs. 450", "450"), ("₹ 99.90", "99.90"), ("(75.00)", "-75.00"),
                                        ("1.234,56", "1234.56"), ("$1,000", "1000")])
def test_amounts(text, value):
    assert parse_amount(text) == Decimal(value)


@pytest.mark.parametrize("text,iso,ambiguous", [("04-12-2026", "2026-12-04", True), ("25/12/2026", "2026-12-25", False),
                                                ("December 4, 2026", "2026-12-04", False),
                                                ("4th Dec 2026", "2026-12-04", False), ("31-02-2026", None, False)])
def test_dates(text, iso, ambiguous):
    assert parse_date(text) == (iso, ambiguous)


def test_missing_values_stay_empty_rather_than_guessed():
    ir = {"pages": [{"width": 600, "height": 800, "lines": [
        {"text": "INVOICE", "bbox": [0, 0, 50, 10], "ocr": False, "conf": None}]}], "tables": []}
    result = extract(ir)
    assert result["doc_type"] == "invoice"
    assert not any(result["fields"].values())


@pytest.mark.docling
def test_office_and_scanned_inputs(tmp_path):
    """DOCX through Docling, and a rasterised invoice through OCR."""
    import docx

    from app.extraction.sandbox import Sandbox
    from tests.samples import generate as g

    d = docx.Document()
    for line in ["Quotation", "Konkan Logistics LLP", "Quotation No: Q-55", "Quotation Date: 14-12-2026"]:
        d.add_paragraph(line)
    table = d.add_table(rows=2, cols=4)
    for row, values in zip(table.rows, [["Description", "Qty", "Rate", "Amount"], ["Freight", "2", "500.00", "1000.00"]],
                           strict=True):
        for cell, value in zip(row.cells, values, strict=True):
            cell.text = value
    d.add_paragraph("Total: INR 1,000.00")
    d.save(tmp_path / "q.docx")
    truth = g.record(7)
    image = g.scan(g.render(tmp_path / "s.pdf", g.classic, truth), tmp_path / "s.png")
    box = Sandbox()
    try:
        quote = extract(box.extract(str(tmp_path / "q.docx"), 300, 2500, 1.4))
        scanned = extract(box.extract(str(image), 300, 2500, 1.4))
    finally:
        box.close()
    assert quote["doc_type"] == "quotation" and quote["fields"]["quote_number"] == "Q-55"
    assert quote["line_items"][0]["line_total"] == "1000.00"
    assert scanned["fields"]["invoice_number"] == truth["invoice_number"]
    assert scanned["fields"]["total"] == truth["total"]
    assert scanned["meta"]["total"]["ocr_confidence"] > 0.5
