"""AI-assisted offer letter intelligence: PDF validation, extraction, and consistency checks."""
import datetime
import io
import re
import shutil
from decimal import Decimal, InvalidOperation

import pymupdf
from rapidfuzz import fuzz

from core.services.audit import compute_sha256_bytes

MAX_OFFER_PDF_BYTES = 10 * 1024 * 1024  # 10 MB

EMAIL_REGEX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

FEE_DEMAND_PATTERNS = [
    ("security_deposit", re.compile(r"\b(?:refundable\s+)?security\s+deposit\b", re.I)),
    ("registration_fee", re.compile(r"\b(?:registration|application|processing|onboarding)\s+(?:fee|fees|charge|charges)\b", re.I)),
    ("training_or_laptop_fee", re.compile(r"\b(?:training|laptop|kit|equipment|document\s+verification)\s+(?:fee|deposit|charge|charges)\b", re.I)),
    ("upfront_payment", re.compile(r"\b(?:pay|transfer|deposit|remit)\s+(?:rs\.?|inr|₹|\$)?\s*[\d,]+.*?(?:before\s+joining|prior\s+to\s+onboarding|to\s+confirm|upi)\b", re.I)),
    ("upi_payment_demand", re.compile(r"\bupi\s*(?:id|payment|transfer)?\b.*?\b(?:fee|deposit|charge|rs\.?|₹|inr)\b", re.I)),
]

DATE_FORMATS = [
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%d %B, %Y",
    "%d %b, %Y",
]


def validate_pdf_upload(uploaded_file, max_bytes: int = MAX_OFFER_PDF_BYTES) -> bytes:
    """Validate uploaded PDF extension, file size, and magic header bytes."""
    if uploaded_file is None:
        raise ValueError("Please select a PDF offer letter to upload.")

    filename = getattr(uploaded_file, "name", "") or ""
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files (.pdf) are accepted for offer analysis.")

    if uploaded_file.size == 0:
        raise ValueError("The uploaded PDF file is empty.")
    if uploaded_file.size > max_bytes:
        raise ValueError(f"PDF file size exceeds the {max_bytes // (1024 * 1024)} MB limit.")

    uploaded_file.seek(0)
    raw_bytes = uploaded_file.read()
    uploaded_file.seek(0)

    if not raw_bytes.startswith(b"%PDF-"):
        raise ValueError("Uploaded file does not have a valid PDF signature header (%PDF-).")

    return raw_bytes


def normalize_text(text: str) -> str:
    """Collapse whitespace and lowercase text for comparison and similarity checks."""
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _parse_date_candidate(raw_value: str) -> datetime.date | None:
    """Attempt deterministic date parsing from common document date formats."""
    if not raw_value:
        return None
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", raw_value.strip(), flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _parse_ctc(raw_ctc: str) -> tuple[Decimal | None, str]:
    """Parse annual CTC numeric value and currency if unambiguously recognizable."""
    if not raw_ctc:
        return None, "INR"
    currency = "USD" if "$" in raw_ctc or "USD" in raw_ctc.upper() else "INR"
    lpa_match = re.search(r"(\d+(?:\.\d+)?)\s*LPA\b", raw_ctc, re.I)
    if lpa_match:
        try:
            return (Decimal(lpa_match.group(1)) * Decimal("100000")).quantize(Decimal("0.01")), "INR"
        except InvalidOperation:
            return None, currency

    num_match = re.search(r"(\d[\d,]*(?:\.\d{1,2})?)", raw_ctc)
    if num_match:
        numeric_str = num_match.group(1).replace(",", "")
        try:
            val = Decimal(numeric_str).quantize(Decimal("0.01"))
            if val > 0:
                return val, currency
        except InvalidOperation:
            pass
    return None, currency


KNOWN_LABEL_PREFIX_REGEX = re.compile(
    r"^\s*(?:Company Name|Company|Employer|Issuing Company|Organization|Organisation|"
    r"Offer Reference Number|Offer Reference No|Offer Reference|Offer Ref|Reference Number|Reference No|Ref No|Offer ID|"
    r"Offer Date|Date of Issue|Issued On|Letter Date|Date|"
    r"Candidate Name|Candidate|Applicant Name|Name of Candidate|To|"
    r"Job Role|Role|Designation|Position|Job Title|Title|Offered Role|Job Designation|"
    r"Annual CTC|Total Annual CTC|CTC|Compensation|Annual Compensation|Salary|Package|"
    r"Joining Date|Date of Joining|Start Date|Expected Joining Date|"
    r"HR Name|Recruiter Name|Authorized Signatory|HR Contact|Signed By|"
    r"HR Email|Recruiter Email|Official Email|Contact Email|Reply To)\s*[:\-–]?\s*$",
    re.I,
)


def _extract_labeled_value(lines: list[str], labels: tuple[str, ...]) -> tuple[str, str]:
    """Extract value from 'Label: Value' or two-column 'Label:\\nValue' lines without fabricating missing fields."""
    label_pattern = "|".join(re.escape(lbl) for lbl in labels)
    inline_regex = re.compile(rf"^\s*(?:{label_pattern})\s*[:\-–]\s*(.+?)\s*$", re.I)
    standalone_regex = re.compile(rf"^\s*(?:{label_pattern})\s*[:\-–]\s*$", re.I)

    for idx, line in enumerate(lines):
        m = inline_regex.match(line)
        if m:
            val = m.group(1).strip()
            if val and len(val) >= 2 and not KNOWN_LABEL_PREFIX_REGEX.match(val):
                return val, "EXTRACTED"
        if standalone_regex.match(line) and idx + 1 < len(lines):
            next_val = lines[idx + 1].strip()
            if next_val and len(next_val) >= 2 and not KNOWN_LABEL_PREFIX_REGEX.match(next_val):
                return next_val, "EXTRACTED"
    return "", "MISSING"


def _extract_company_name(lines: list[str], full_text: str) -> tuple[str, str]:
    val, status = _extract_labeled_value(
        lines,
        ("Company Name", "Company", "Employer", "Issuing Company", "Organization", "Organisation"),
    )
    if val:
        return val, status

    # Check top 8 header lines for corporate entity patterns
    corp_regex = re.compile(
        r"^([A-Z][A-Za-z0-9&.,'() -]{2,80}\b(?:Pvt\.?\s*Ltd\.?|Private\s+Limited|Limited|Ltd\.?|LLP|Inc\.?|Technologies|Solutions|Systems|Analytics|Labs))\b"
    )
    for line in lines[:10]:
        m = corp_regex.search(line.strip())
        if m:
            return m.group(1).strip(" ,.-"), "EXTRACTED"

    # Fallback: "welcome to <Company>" or "offer from <Company>"
    phrase = re.search(
        r"(?:welcome\s+to|employment\s+with|offer\s+(?:of\s+employment\s+)?(?:from|at))\s+([A-Z][A-Za-z0-9&.,' -]{2,70})",
        full_text,
    )
    if phrase:
        candidate = phrase.group(1).split("\n")[0].strip(" .,;:")
        if len(candidate) >= 3:
            return candidate, "UNCERTAIN"
    return "", "MISSING"


def _extract_candidate_name(lines: list[str], full_text: str) -> tuple[str, str]:
    val, status = _extract_labeled_value(
        lines,
        ("Candidate Name", "Candidate", "Applicant Name", "Name of Candidate", "To"),
    )
    if val and "@" not in val:
        return val, status

    dear_match = re.search(r"\bDear\s+(?:Mr\.|Ms\.|Mrs\.|Dr\.)?\s*([A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){0,3})\s*[,:]", full_text)
    if dear_match:
        return dear_match.group(1).strip(), "EXTRACTED"
    return "", "MISSING"


def _extract_designation(lines: list[str], full_text: str) -> tuple[str, str]:
    val, status = _extract_labeled_value(
        lines,
        ("Job Designation", "Job Role", "Role", "Designation", "Position", "Job Title", "Title", "Offered Role"),
    )
    if val:
        return val, status

    role_match = re.search(
        r"(?:position\s+of|role\s+of|designation\s+of|appointed\s+as)\s+(?:a\s+|an\s+)?([A-Z][A-Za-z0-9/& -]{2,70}?)(?:\s+(?:at|with|in|effective|on)\b|[.,\n])",
        full_text,
    )
    if role_match:
        return role_match.group(1).strip(), "UNCERTAIN"
    return "", "MISSING"


def _extract_ctc(lines: list[str], full_text: str) -> tuple[str, str]:
    val, status = _extract_labeled_value(
        lines,
        ("Annual CTC", "Total Annual CTC", "CTC", "Compensation", "Annual Compensation", "Salary", "Package"),
    )
    if val:
        return val, status

    inline = re.search(
        r"((?:₹|Rs\.?|INR|\$|USD)\s*[\d,]+(?:\.\d{1,2})?(?:\s*(?:per\s+annum|p\.a\.|/\s*year|LPA))?|\d+(?:\.\d+)?\s*LPA)",
        full_text,
        re.I,
    )
    if inline:
        return inline.group(1).strip(), "UNCERTAIN"
    return "", "MISSING"


def _extract_date_field(lines: list[str], labels: tuple[str, ...]) -> tuple[datetime.date | None, str, str]:
    val, status = _extract_labeled_value(lines, labels)
    if not val:
        return None, "", "MISSING"
    parsed = _parse_date_candidate(val)
    if parsed:
        return parsed, val, "EXTRACTED"
    # Search for a date substring inside the extracted line value
    sub = re.search(
        r"(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})",
        val,
    )
    if sub:
        parsed = _parse_date_candidate(sub.group(1))
        if parsed:
            return parsed, sub.group(1), "EXTRACTED"
    return None, val, "UNCERTAIN"


def _extract_offer_reference(lines: list[str], full_text: str) -> tuple[str, str]:
    val, status = _extract_labeled_value(
        lines,
        ("Offer Reference Number", "Offer Reference No", "Offer Reference", "Offer Ref", "Reference Number", "Reference No", "Ref No", "Offer ID"),
    )
    if val:
        return val, status

    ref_match = re.search(r"\b(?:Ref(?:\.|erence)?\s*(?:No\.?|ID)?\s*[:#-]?\s*)([A-Z0-9][A-Z0-9/_-]{4,32})\b", full_text)
    if ref_match:
        return ref_match.group(1).strip(), "UNCERTAIN"
    return "", "MISSING"


def _extract_recruiter_info(lines: list[str], full_text: str) -> tuple[str, str, str]:
    recruiter_name, _ = _extract_labeled_value(
        lines,
        ("HR Name", "Recruiter Name", "Authorized Signatory", "HR Contact", "Signed By"),
    )
    # Remove trailing email from recruiter name if present
    if "@" in recruiter_name:
        recruiter_name = EMAIL_REGEX.sub("", recruiter_name).strip(" ()<>,-")

    labeled_email, _ = _extract_labeled_value(
        lines,
        ("HR Email", "Recruiter Email", "Official Email", "Contact Email", "Reply To"),
    )
    emails = EMAIL_REGEX.findall(labeled_email) if labeled_email else []
    if not emails:
        emails = EMAIL_REGEX.findall(full_text)

    if emails:
        # Deduplicate preserving order
        seen = []
        for em in emails:
            low = em.lower()
            if low not in seen:
                seen.append(low)
        # Prefer email with hr/recruit/talent/careers if multiple
        chosen = seen[0]
        for em in seen:
            if any(k in em for k in ("hr", "recruit", "talent", "career", "people")):
                chosen = em
                break
        return recruiter_name, chosen, "EXTRACTED"
    return recruiter_name, "", "MISSING"


def _run_optional_ocr(doc) -> tuple[str, str]:
    """Attempt optional Tesseract OCR only when binary and pytesseract are available."""
    if not shutil.which("tesseract"):
        return "", "PyMuPDF text layer only (Tesseract binary not installed on host)."
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return "", "PyMuPDF text layer only (pytesseract package not installed)."

    ocr_chunks = []
    for page in doc:
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        ocr_chunks.append(pytesseract.image_to_string(img))
    return "\n".join(ocr_chunks).strip(), "Tesseract OCR fallback executed on low-text pages."


def extract_offer_intelligence(
    pdf_bytes: bytes,
    original_filename: str,
    candidate_name_hint: str = "",
) -> dict:
    """
    Extract structured offer metadata, fee-demand signals, and consistency checks from a PDF.
    Missing or uncertain fields are explicitly surfaced as MISSING / UNCERTAIN.
    """
    sha256_hash = compute_sha256_bytes(pdf_bytes)
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Unable to parse PDF file structure: {exc}") from exc

    page_count = len(doc)
    raw_metadata = {k: str(v) for k, v in (doc.metadata or {}).items() if v}
    page_texts = [page.get_text("text") for page in doc]
    extracted_text = "\n".join(page_texts).strip()
    extraction_method = "PYMUPDF"
    ocr_note = ""

    if len(extracted_text) < 80:
        ocr_text, ocr_note = _run_optional_ocr(doc)
        if ocr_text:
            extracted_text = f"{extracted_text}\n{ocr_text}".strip()
            extraction_method = "OCR" if not "".join(page_texts).strip() else "MIXED"
    doc.close()

    lines = [ln.strip() for ln in extracted_text.splitlines() if ln.strip()]
    normalized = normalize_text(extracted_text)

    company_name, company_status = _extract_company_name(lines, extracted_text)
    candidate_name, candidate_status = _extract_candidate_name(lines, extracted_text)
    job_designation, role_status = _extract_designation(lines, extracted_text)
    annual_ctc_raw, ctc_status = _extract_ctc(lines, extracted_text)
    annual_ctc_numeric, currency = _parse_ctc(annual_ctc_raw)
    offer_date, offer_date_raw, offer_date_status = _extract_date_field(
        lines, ("Offer Date", "Date of Issue", "Issued On", "Letter Date", "Date")
    )
    joining_date, joining_date_raw, joining_date_status = _extract_date_field(
        lines, ("Joining Date", "Date of Joining", "Start Date", "Expected Joining Date")
    )
    offer_ref, offer_ref_status = _extract_offer_reference(lines, extracted_text)
    recruiter_name, recruiter_email, recruiter_email_status = _extract_recruiter_info(lines, extracted_text)

    # Suspicious fee demand detection
    fee_indicators = []
    for code, pattern in FEE_DEMAND_PATTERNS:
        for m in pattern.finditer(extracted_text):
            snippet_start = max(0, m.start() - 35)
            snippet_end = min(len(extracted_text), m.end() + 55)
            snippet = re.sub(r"\s+", " ", extracted_text[snippet_start:snippet_end]).strip()
            fee_indicators.append({"code": code, "matched_phrase": m.group(0), "snippet": snippet})
            break

    # Consistency checks
    consistency_checks = []
    if len(extracted_text) >= 80:
        consistency_checks.append(
            {"code": "PDF_READABLE", "status": "PASS", "message": f"PDF text layer readable ({page_count} page(s), {len(extracted_text)} characters)."}
        )
    else:
        consistency_checks.append(
            {"code": "LOW_TEXT", "status": "WARN", "message": f"Minimal machine-readable text found. {ocr_note}"}
        )

    critical_missing = []
    for label, status in (
        ("Company Name", company_status),
        ("Job Designation", role_status),
        ("Annual CTC", ctc_status),
        ("Offer Reference Number", offer_ref_status),
        ("Recruiter Email", recruiter_email_status),
    ):
        if status == "MISSING":
            critical_missing.append(label)

    if critical_missing:
        consistency_checks.append(
            {
                "code": "MISSING_CRITICAL_FIELDS",
                "status": "WARN",
                "message": f"Missing fields not silently invented: {', '.join(critical_missing)}.",
            }
        )
    else:
        consistency_checks.append(
            {"code": "FIELDS_COMPLETE", "status": "PASS", "message": "All core offer metadata fields were located in the document."}
        )

    if offer_date and joining_date and joining_date < offer_date:
        consistency_checks.append(
            {
                "code": "DATE_ORDER_CONFLICT",
                "status": "CONFLICT",
                "message": f"Joining date ({joining_date}) appears earlier than offer date ({offer_date}).",
            }
        )

    if candidate_name_hint and candidate_name:
        name_similarity = fuzz.token_sort_ratio(candidate_name_hint.lower(), candidate_name.lower())
        if name_similarity < 65:
            consistency_checks.append(
                {
                    "code": "CANDIDATE_NAME_DIFFERS",
                    "status": "WARN",
                    "message": f"Document candidate name '{candidate_name}' differs from profile name '{candidate_name_hint}'.",
                }
            )

    if fee_indicators:
        consistency_checks.append(
            {
                "code": "FEE_LANGUAGE_DETECTED",
                "status": "CONFLICT",
                "message": f"Detected {len(fee_indicators)} recruitment fee / deposit clause(s) requiring review.",
            }
        )

    extracted_count = sum(
        1
        for st in (company_status, candidate_status, role_status, ctc_status, offer_date_status, joining_date_status, offer_ref_status, recruiter_email_status)
        if st == "EXTRACTED"
    )
    confidence = "HIGH" if extracted_count >= 6 else ("MEDIUM" if extracted_count >= 3 else "LOW")

    return {
        "sha256_hash": sha256_hash,
        "original_filename": original_filename,
        "page_count": page_count,
        "extraction_method": extraction_method,
        "extraction_confidence": confidence,
        "ocr_note": ocr_note,
        "extracted_text": extracted_text,
        "normalized_text": normalized,
        "pdf_metadata": raw_metadata,
        "fields": {
            "company_name": company_name,
            "candidate_name": candidate_name,
            "job_designation": job_designation,
            "annual_ctc_raw": annual_ctc_raw,
            "annual_ctc_numeric": str(annual_ctc_numeric) if annual_ctc_numeric is not None else None,
            "currency": currency,
            "offer_date": offer_date.isoformat() if offer_date else None,
            "offer_date_raw": offer_date_raw,
            "joining_date": joining_date.isoformat() if joining_date else None,
            "joining_date_raw": joining_date_raw,
            "offer_reference_number": offer_ref,
            "recruiter_name": recruiter_name,
            "recruiter_email": recruiter_email,
        },
        "field_status": {
            "company_name": company_status,
            "candidate_name": candidate_status,
            "job_designation": role_status,
            "annual_ctc": ctc_status,
            "offer_date": offer_date_status,
            "joining_date": joining_date_status,
            "offer_reference_number": offer_ref_status,
            "recruiter_email": recruiter_email_status,
        },
        "fee_indicators": fee_indicators,
        "consistency_checks": consistency_checks,
    }
