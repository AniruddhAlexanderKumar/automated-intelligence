"""Docling adapter. Runs inside a disposable child process (see sandbox.py).

Produces a small, JSON-serialisable intermediate representation (IR):
  {"pages":[{"width","height","lines":[{"text","bbox":[l,t,r,b],"ocr","conf"}]}],
   "tables":[{"page","rows":[[str]]}], "previews":[png bytes], "engine": str}
Bounding boxes use a top-left origin.
"""
import io
import os
from functools import lru_cache
from pathlib import Path

MAX_IMAGE_SIDE = 1700
MIN_TEXT_CHARS_PER_PAGE = 20


@lru_cache(maxsize=1)  # the sandbox restarts the process before switching OCR mode
def _converter(ocr: bool):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions, TableFormerMode
    from docling.datamodel.settings import settings as docling_settings
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    docling_settings.perf.page_batch_size = 1  # keeps memory bounded on small servers
    o = PdfPipelineOptions()
    o.do_ocr = ocr
    o.ocr_options = RapidOcrOptions(backend="onnxruntime")
    o.do_table_structure = True
    o.table_structure_options.mode = TableFormerMode.FAST
    o.layout_batch_size = o.ocr_batch_size = o.table_batch_size = 1
    o.generate_parsed_pages = True
    o.enable_remote_services = False
    return DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=o),
        InputFormat.IMAGE: ImageFormatOption(pipeline_options=o),
    })


def needs_ocr(path: str) -> bool | None:
    """True for images and scanned PDFs, False for digital PDFs, None for office files."""
    suffix = Path(path).suffix.lower()
    if suffix in (".docx", ".xlsx"):
        return None
    if suffix != ".pdf":
        return True
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    try:
        return any(len(p.get_textpage().get_text_range().strip()) < MIN_TEXT_CHARS_PER_PAGE for p in pdf)
    finally:
        pdf.close()


def _png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False)
    return buf.getvalue()


def _fit(img):
    img = img.convert("RGB")
    img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    return img


def _consume(result, ir: dict, page_offset: int = 0) -> None:
    for page in result.pages:
        cells = page.parsed_page.textline_cells if page.parsed_page else page.cells
        lines = []
        for c in cells:
            text = c.text.strip()
            if not text:
                continue
            box = c.rect.to_bounding_box()
            if box.coord_origin.name == "BOTTOMLEFT":
                box = box.to_top_left_origin(page.size.height)
            lines.append({"text": text, "bbox": [box.l, box.t, box.r, box.b], "ocr": bool(c.from_ocr),
                          "conf": float(c.confidence) if c.from_ocr else None})
        ir["pages"].append({"width": page.size.width, "height": page.size.height, "lines": lines})
    for table in result.document.tables:
        page_no = (table.prov[0].page_no if table.prov else 1) - 1
        ir["tables"].append({"page": page_offset + page_no,
                             "rows": [[c.text.strip() for c in row] for row in table.data.grid]})


def extract_ir(path: str, render_scale: float = 1.4) -> dict:
    suffix = Path(path).suffix.lower()
    ir = {"pages": [], "tables": [], "previews": [], "engine": "docling"}
    if suffix in (".docx", ".xlsx"):
        return _office(path, ir)

    from PIL import Image

    scanned = needs_ocr(path)
    if suffix == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(path)
        images = [_fit(page.render(scale=render_scale).to_pil()) for page in pdf]
        pdf.close()
        if not scanned:
            _consume(_converter(False).convert(path), ir)
            ir["previews"] = [_png(i) for i in images]
            return ir
    else:
        images = [_fit(Image.open(path))]

    # Scanned input: OCR one bounded-resolution page image at a time.
    for n, img in enumerate(images):
        tmp = f"{path}.page{n}.png"
        img.save(tmp)
        try:
            _consume(_converter(True).convert(tmp), ir, page_offset=n)
        finally:
            os.unlink(tmp)
        ir["previews"].append(_png(img))
    ir["engine"] = "docling+rapidocr"
    return ir


def _office(path: str, ir: dict) -> dict:
    from docling.document_converter import DocumentConverter

    doc = DocumentConverter().convert(path).document
    lines = []
    for item in doc.texts:
        lines += [t.strip() for t in item.text.split("\n") if t.strip()]
    for table in doc.tables:
        rows = [[c.text.strip() for c in row] for row in table.data.grid]
        ir["tables"].append({"page": 0, "rows": rows})
        for row in rows:
            cells = [c for i, c in enumerate(row) if c and (i == 0 or c != row[i - 1])]
            if cells:
                lines.append("  ".join(cells))
    ir["pages"].append({"width": 1000, "height": max(1, len(lines)) * 20, "lines": [
        {"text": t, "bbox": [0, i * 20, 1000, i * 20 + 14], "ocr": False, "conf": None}
        for i, t in enumerate(lines)]})
    return ir
