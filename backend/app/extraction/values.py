import re
from datetime import date
from decimal import Decimal, InvalidOperation

MONEY_RE = re.compile(r"\(?-?\s*(?:(?:INR|USD|EUR|GBP|AED|SGD|Rs\.?|₹|\$|€|£)\s*)?-?\d[\d,.\s']*\d\)?|\(?-?\d\)?")
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_amount(text: str) -> Decimal | None:
    if text is None:
        return None
    s = str(text).strip()
    negative = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = re.sub(r"(?i)\b(INR|USD|EUR|GBP|AED|SGD)(?![A-Za-z])|Rs\.?|[₹$€£()\s'\-]|/$", "", s).rstrip(".,")
    if not s or not re.fullmatch(r"\d[\d.,]*", s):
        return None
    if re.search(r",\d{1,2}$", s) and (s.count(",") == 1):  # 1.234,56
        s = s.replace(".", "").replace(",", ".")
    else:  # 1,234.56 and Indian 1,23,456.00
        s = s.replace(",", "")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value.quantize(Decimal('0.01'))}"


def last_amount(text: str) -> Decimal | None:
    """Right-most monetary value in a string, ignoring percentages."""
    cleaned = re.sub(r"\d+(?:\.\d+)?\s*%", " ", text)
    for match in reversed(MONEY_RE.findall(cleaned)):
        value = parse_amount(match)
        if value is not None:
            return value
    return None


DATE_RE = re.compile(
    r"\b(\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}"
    r"|\d{1,2}(?:st|nd|rd|th)?[ \-](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[ ,\-]+\d{2,4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4})\b", re.I)


def parse_date(text: str) -> tuple[str | None, bool]:
    """Returns (ISO date, ambiguous). Numeric dates are read day-first (Indian convention)."""
    if not text:
        return None, False
    match = DATE_RE.search(text)
    if not match:
        return None, False
    s = match.group(1)
    ambiguous = False
    try:
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", s):
            y, mo, d = map(int, s.split("-"))
        elif re.fullmatch(r"\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}", s):
            d, mo, y = map(int, re.split(r"[\-/.]", s))
            if mo > 12 >= d:
                d, mo = mo, d
            else:
                ambiguous = d <= 12 and mo <= 12 and d != mo
        else:
            word = re.search(r"[A-Za-z]{3,}", re.sub(r"(?<=\d)(st|nd|rd|th)", "", s)).group().lower()[:3]
            nums = [int(n) for n in re.findall(r"\d+", s)]
            d, mo, y = nums[0], MONTHS[word], nums[1]
        if y < 100:
            y += 2000
        return date(y, mo, d).isoformat(), ambiguous
    except (ValueError, KeyError, IndexError):
        return None, False


def detect_currency(text: str) -> str | None:
    for code, pattern in (("INR", r"\bINR(?![A-Za-z])|₹|\bRs\.?(?=\s?\d)|\bRupees\b"), ("USD", r"\bUSD\b|US\$"),
                          ("EUR", r"\bEUR\b|€"), ("GBP", r"\bGBP\b|£"), ("USD", r"\$\s?\d"),
                          ("AED", r"\bAED\b"), ("SGD", r"\bSGD\b|S\$"),
                          ("GBP", r"GBP(?=\s?\d)"), ("EUR", r"EUR(?=\s?\d)"), ("USD", r"USD(?=\s?\d)")):
        if re.search(pattern, text):
            return code
    return None
