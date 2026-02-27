"""
consumer_medical_ai/services/ocr_service.py
Extracts text and structured fields from scanned medical bills using
Tesseract OCR with PDF/image pre-processing.

Platform notes:
  Linux   : sudo apt install tesseract-ocr poppler-utils
  macOS   : brew install tesseract poppler
  Windows : handled by Install-And-Run.ps1 (winget)
  All     : TESSERACT_CMD and POPPLER_PATH can be overridden in .env
"""

from __future__ import annotations
import io
import os
import re
import sys
import shutil
import logging
from pathlib import Path
from typing import Optional

import pytesseract
from PIL import Image, ImageEnhance, ImageFilter

logger = logging.getLogger(__name__)


# ── Configure Tesseract path (cross-platform) ──────────────────────────────
def _configure_tesseract() -> None:
    from ..core.settings import get_settings
    s = get_settings()
    tess_path = Path(s.tesseract_cmd)

    if tess_path.exists():
        pytesseract.pytesseract.tesseract_cmd = str(tess_path)
        return

    # Auto-discover via PATH (works on Linux/macOS after apt/brew install)
    found = shutil.which("tesseract")
    if found:
        pytesseract.pytesseract.tesseract_cmd = found
        logger.info(f"Tesseract found via PATH: {found}")
        return

    # Windows fallback search
    if sys.platform == "win32":
        win_candidates = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.join(os.environ.get("LOCALAPPDATA", ""),
                         r"Programs\Tesseract-OCR\tesseract.exe"),
        ]
        for c in win_candidates:
            if Path(c).exists():
                pytesseract.pytesseract.tesseract_cmd = c
                logger.info(f"Tesseract found (Windows fallback): {c}")
                return

    logger.warning(
        "Tesseract not found. OCR will fall back to pdfplumber text extraction.\n"
        "  Linux  : sudo apt install tesseract-ocr\n"
        "  macOS  : brew install tesseract\n"
        "  Windows: winget install UB-Mannheim.TesseractOCR"
    )


_configure_tesseract()


# ── Image pre-processing ───────────────────────────────────────────────────
def _preprocess_image(img: Image.Image) -> Image.Image:
    """
    Apply a medical-document-optimised pre-processing pipeline:
    grayscale → contrast boost → sharpening → binarisation.
    This dramatically improves OCR accuracy on scanned bills.
    """
    img = img.convert("L")                                      # Grayscale
    img = ImageEnhance.Contrast(img).enhance(2.2)              # Boost contrast
    img = img.filter(ImageFilter.SHARPEN)                      # Sharpen edges
    img = img.filter(ImageFilter.MedianFilter(size=3))         # Remove noise
    # Adaptive binarisation via a simple threshold
    threshold = 140
    img = img.point(lambda x: 255 if x > threshold else 0, "L")
    return img


# ── OCR extraction ─────────────────────────────────────────────────────────
def extract_text_from_image(image_bytes: bytes) -> str:
    """Run Tesseract OCR on raw image bytes. Returns raw text string."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = _preprocess_image(img)
        config = "--psm 6 --oem 3"
        text = pytesseract.image_to_string(img, lang="eng", config=config)
        return text.strip()
    except Exception as e:
        logger.error(f"OCR extraction failed: {e}")
        return ""


def extract_text_from_pdf(pdf_path: str) -> str:
    """
    Convert PDF pages to images then OCR each page.
    Falls back to pdfplumber direct text extraction.
    """
    from ..core.settings import get_settings
    s = get_settings()

    # Try pdf2image + Tesseract first
    try:
        from pdf2image import convert_from_path
        poppler_path = s.poppler_path
        kwargs: dict = {}
        # On Linux/macOS poppler_path is empty → pdf2image uses PATH automatically
        if poppler_path:
            kwargs["poppler_path"] = str(poppler_path)

        images = convert_from_path(pdf_path, dpi=300, **kwargs)
        pages_text = []
        for i, img in enumerate(images):
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            page_text = extract_text_from_image(buf.getvalue())
            pages_text.append(page_text)
            logger.debug(f"OCR'd page {i+1}/{len(images)}: {len(page_text)} chars")
        return "\n\n--- PAGE BREAK ---\n\n".join(pages_text)

    except Exception as e:
        logger.warning(f"pdf2image OCR failed ({e}), falling back to pdfplumber")

    # Fallback: pdfplumber direct text extraction
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            texts = []
            for page in pdf.pages:
                t = page.extract_text() or ""
                texts.append(t)
            return "\n\n--- PAGE BREAK ---\n\n".join(texts)
    except Exception as e:
        logger.error(f"pdfplumber extraction also failed: {e}")
        return ""


# ── Structured field parser ────────────────────────────────────────────────
class BillParser:
    """
    Parse raw OCR text into a structured dict of medical bill fields.
    Uses regex heuristics tuned for common US billing formats.
    """

    # CPT code: 5 digits, optionally followed by modifier
    CPT_PATTERN    = re.compile(r"\b(\d{5})(?:-[A-Z0-9]{2})?\b")
    # HCPCS: letter + 4 digits
    HCPCS_PATTERN  = re.compile(r"\b([A-V][0-9]{4})\b")
    # Dollar amounts
    DOLLAR_PATTERN = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)")
    # Dates
    DATE_PATTERN   = re.compile(
        r"\b(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})\b|"
        r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})\b",
        re.IGNORECASE
    )
    # NPI (10-digit provider identifier)
    NPI_PATTERN    = re.compile(r"NPI[:\s#]*(\d{10})")
    # ICD-10 diagnosis codes
    ICD_PATTERN    = re.compile(r"\b([A-Z]\d{2}(?:\.\d{1,4})?)\b")

    # Keywords that suggest totals
    TOTAL_KW   = re.compile(r"(?:total|amount\s+due|balance\s+due|amount\s+billed)", re.IGNORECASE)
    COVERED_KW = re.compile(r"(?:insurance\s+paid|plan\s+paid|covered\s+amount|benefit\s+paid)", re.IGNORECASE)
    OWED_KW    = re.compile(r"(?:patient\s+responsibility|your\s+share|amount\s+owed|you\s+owe)", re.IGNORECASE)

    def parse(self, raw_text: str) -> dict:
        lines = raw_text.splitlines()
        return {
            "provider_name":   self._find_provider(lines),
            "bill_date":       self._find_date(raw_text),
            "npi":             self._find_npi(raw_text),
            "total_charged":   self._find_amount_near_keyword(lines, self.TOTAL_KW),
            "total_covered":   self._find_amount_near_keyword(lines, self.COVERED_KW),
            "patient_owed":    self._find_amount_near_keyword(lines, self.OWED_KW),
            "cpt_codes":       list(dict.fromkeys(self.CPT_PATTERN.findall(raw_text))),
            "hcpcs_codes":     list(dict.fromkeys(self.HCPCS_PATTERN.findall(raw_text))),
            "icd10_codes":     list(dict.fromkeys(self.ICD_PATTERN.findall(raw_text)))[:10],
            "line_items":      self._parse_line_items(lines),
            "raw_text_length": len(raw_text),
        }

    def _find_provider(self, lines: list[str]) -> str:
        """Provider name is usually in the first 10 lines."""
        for line in lines[:10]:
            stripped = line.strip()
            if len(stripped) > 4 and not self.DOLLAR_PATTERN.search(stripped):
                if not any(kw in stripped.lower() for kw in ("date", "page", "patient", "account")):
                    return stripped
        return ""

    def _find_date(self, text: str) -> str:
        m = self.DATE_PATTERN.search(text)
        return (m.group(1) or m.group(2) or "").strip() if m else ""

    def _find_npi(self, text: str) -> str:
        m = self.NPI_PATTERN.search(text)
        return m.group(1) if m else ""

    def _find_amount_near_keyword(self, lines: list[str], pattern: re.Pattern) -> float:
        for i, line in enumerate(lines):
            if pattern.search(line):
                # Check this line and the next two for a dollar amount
                for check in lines[i:i+3]:
                    amounts = self.DOLLAR_PATTERN.findall(check)
                    if amounts:
                        try:
                            return float(amounts[-1].replace(",", ""))
                        except ValueError:
                            pass
        return 0.0

    def _parse_line_items(self, lines: list[str]) -> list[dict]:
        """
        Attempt to extract line-item rows.
        A line item typically contains: date, CPT code, description, and amounts.
        """
        items = []
        for line in lines:
            cpt_matches = self.CPT_PATTERN.findall(line)
            amounts = self.DOLLAR_PATTERN.findall(line)
            if cpt_matches and amounts:
                try:
                    charged = float(amounts[-1].replace(",", ""))
                except ValueError:
                    charged = 0.0

                # Strip CPT code and amounts to get description
                desc = self.CPT_PATTERN.sub("", line)
                desc = self.DOLLAR_PATTERN.sub("", desc).strip(" -|,")

                items.append({
                    "cpt_code":       cpt_matches[0],
                    "description":    desc[:120],
                    "charged_amount": charged,
                })
        return items


# ── Public API ────────────────────────────────────────────────────────────
def process_bill_file(file_path: str) -> tuple[str, dict]:
    """
    Main entry point: given a file path, extract raw text and structured data.
    Returns (raw_text, structured_dict).
    Supports: PDF, PNG, JPG, JPEG, TIFF, BMP.
    """
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        raw_text = extract_text_from_pdf(str(path))
    elif suffix in {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp"}:
        raw_text = extract_text_from_image(path.read_bytes())
    else:
        raise ValueError(f"Unsupported file type: {suffix}. Supported: PDF, PNG, JPG, TIFF, BMP")

    parser = BillParser()
    structured = parser.parse(raw_text)
    logger.info(
        f"OCR complete: {path.name} — "
        f"{structured['raw_text_length']} chars, "
        f"{len(structured['cpt_codes'])} CPT codes, "
        f"{len(structured['line_items'])} line items"
    )
    return raw_text, structured
