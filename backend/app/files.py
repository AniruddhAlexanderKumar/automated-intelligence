"""Upload validation and optional malware scanning. Content decides the type, not the name."""
import io
import socket
import struct
import zipfile

from fastapi import HTTPException

from .config import get_settings

TYPES = {
    "pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def clean_name(name: str) -> str:
    name = (name or "document").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '<>:"|?*')
    return name.strip(". ")[:200] or "document"


def inspect(data: bytes, filename: str) -> tuple[str, int]:
    """Returns (extension, page_count) or raises 422."""
    s = get_settings()
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    ext = "jpg" if ext == "jpeg" else ext
    if ext not in TYPES:
        raise HTTPException(422, "Unsupported file type. Use PDF, PNG, JPG, DOCX or XLSX.")
    if not data:
        raise HTTPException(422, "File is empty")
    if len(data) > s.max_file_mb * 1024 * 1024:
        raise HTTPException(422, f"File exceeds {s.max_file_mb} MB")
    pages = 1
    try:
        if ext == "pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(data)
            pages = len(pdf)
            pdf.close()
        elif ext in ("png", "jpg"):
            magic = b"\x89PNG\r\n\x1a\n" if ext == "png" else b"\xff\xd8\xff"
            if not data.startswith(magic):
                raise ValueError
            from PIL import Image

            with Image.open(io.BytesIO(data)) as img:
                if img.width * img.height > 40_000_000:
                    raise HTTPException(422, "Image is too large (40 megapixel limit)")
                img.verify()
        else:
            _check_office(data, "word/" if ext == "docx" else "xl/")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "File is corrupt, encrypted or does not match its extension") from None
    if pages > s.max_pages:
        raise HTTPException(422, f"Document exceeds {s.max_pages} pages")
    scan(data)
    return ext, pages


def _check_office(data: bytes, root: str) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if "[Content_Types].xml" not in names or not any(n.startswith(root) for n in names):
            raise ValueError
        total = sum(i.file_size for i in infos)
        if len(infos) > 2000 or total > 100 * 1024 * 1024 or total > max(len(data), 1) * 200:
            raise HTTPException(422, "Office file expands to an unsafe size")
        if any(n.startswith("/") or ".." in n.split("/") for n in names):
            raise HTTPException(422, "Office file contains unsafe paths")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise HTTPException(422, "Macro-enabled files are not accepted")


def scan(data: bytes) -> None:
    """ClamAV INSTREAM. Fails closed when REQUIRE_MALWARE_SCAN=true."""
    s = get_settings()
    if not s.clamav_host:
        if s.require_malware_scan:
            raise HTTPException(503, "Malware scanner is not configured")
        return
    try:
        with socket.create_connection((s.clamav_host, s.clamav_port), timeout=30) as sock:
            sock.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), 65536):
                chunk = data[i:i + 65536]
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            reply = sock.recv(4096)
    except OSError:
        raise HTTPException(503, "Malware scanner is unavailable") from None
    if b"FOUND" in reply:
        raise HTTPException(422, "Malware detected; file rejected")
    if b"OK" not in reply:
        raise HTTPException(503, "Malware scan failed")
