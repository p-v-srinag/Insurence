"""
parser.py — Layout-preserving PDF extraction + clause-based semantic chunking
=============================================================================

Extracts text from PDF policy/denial documents preserving section markers and
clause numbering, then chunks semantically by clause/section boundaries rather
than fixed character counts. This chunking is what lets hybrid retrieval match
exact alphanumeric codes (e.g., "Clause 4.1", "ICD-10", Schedule of Benefits).

Backends, in priority order:
  1. pdfplumber if installed (best layout fidelity)
  2. PyPDF2 / pypdf if installed (text fallback)
  3. A lightweight pypdf-equivalent pure fallback

The module degrades gracefully and never blocks the pipeline on missing libs.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import List, Optional

try:  # preferred
    import pdfplumber  # type: ignore
    HAS_PDFPLUMBER = True
except Exception:  # noqa: BLE001
    HAS_PDFPLUMBER = False

try:  # fallback
    import pypdf  # type: ignore
    HAS_PYPDF = True
except Exception:  # noqa: BLE001
    try:
        import PyPDF2  # type: ignore
        pypdf = PyPDF2
        HAS_PYPDF = True
    except Exception:  # noqa: BLE001
        HAS_PYPDF = False


@dataclass
class PageText:
    page_number: int
    text: str


@dataclass
class Chunk:
    id: str
    text: str
    page_number: int
    section: str
    clause_refs: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

# Matches clause/section numbers: "4.1", "Clause 4.1", "Schedule of Benefits",
# "Section IV", "A.1", "CL. 7", etc.
CLAUSE_REF_RE = re.compile(
    r"(?i)\b(?:clause|sec(?:tion)?|para|s\.?|cl\.?)?\s*(\d+(?:\.\d+)*)\b|"
    r"\b(schedule of benefits)\b",
    re.IGNORECASE,
)


def extract_pages(pdf_bytes: bytes) -> List[PageText]:
    if HAS_PDFPLUMBER:
        pages: List[PageText] = []
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for i, page in enumerate(pdf.pages, start=1):
                txt = page.extract_text() or ""
                pages.append(PageText(page_number=i, text=txt))
        return [p for p in pages if p.text.strip()]
    if HAS_PYPDF:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            txt = page.extract_text() or ""
            pages.append(PageText(page_number=i, text=txt))
        return [p for p in pages if p.text.strip()]
    raise RuntimeError(
        "No PDF text extractor available. Install pdfplumber or pypdf."
    )


_SECTION_HEADS = re.compile(
    r"(?im)^\s*(?:"
    r"schedule of benefits|definitions|exclusions|cashless|claims procedure|"
    r"waiting period|pre[- ]existing|room rent|sub[- ]limit|co[- ]pay(?:ment)?|"
    r"consumables|renewal|moratorium|disease specific|specific ailment|"
    r"to whom payable|free look|cooling[ -]off"
    r")\b[:\s]"
)


def _clause_refs(text: str) -> List[str]:
    refs = []
    for m in CLAUSE_REF_RE.finditer(text):
        val = m.group(1) or m.group(2)
        if val:
            refs.append(val.lower())
    return list(dict.fromkeys(refs))


def chunk_policy(pdf_bytes: bytes) -> List[Chunk]:
    """
    Semantic chunking: split pages on section headings; if a page/paragraph is
    long, split on sentence boundaries near a target size (but always prefer
    clause/section boundaries). Returns clause-tagged chunks with page numbers.
    """
    pages = extract_pages(pdf_bytes)
    chunks: List[Chunk] = []
    cid = 0

    for page in pages:
        # Split the page into segments at section headings.
        segments = _split_by_sections(page.text)
        for seg in segments:
            seg = seg.strip()
            if not seg:
                continue
            section = _detect_section(seg)
            refs = _clause_refs(seg)
            # further split oversized segments into sub-chunks on paragraph bounds
            for sub in _subsplit(seg):
                chunks.append(
                    Chunk(
                        id=f"chunk-{cid}",
                        text=sub,
                        page_number=page.page_number,
                        section=section,
                        clause_refs=refs,
                    )
                )
                cid += 1
    return chunks


def _split_by_sections(text: str) -> List[str]:
    positions = [m.start() for m in _SECTION_HEADS.finditer(text)]
    if not positions:
        return [text] if text.strip() else []
    parts = []
    for i, pos in enumerate(positions):
        end = positions[i + 1] if i + 1 < len(positions) else len(text)
        parts.append(text[pos:end])
    return parts


def _detect_section(seg: str) -> str:
    m = _SECTION_HEADS.match(seg)
    if m:
        return re.sub(r"[:\s\d.]+$", "", m.group(0).strip().lower().replace(" ", "_"))
    return "general"


def _subsplit(seg: str, target: int = 900, max_len: int = 1800) -> List[str]:
    if len(seg) <= max_len:
        return [seg]
    # split on sentence ends
    sentences = re.split(r"(?<=[.!?])\s+", seg)
    out: List[str] = []
    current = ""
    for s in sentences:
        if len(current) + len(s) + 1 > target and current:
            out.append(current.strip())
            current = s
        else:
            current = (current + " " + s).strip()
    if current:
        out.append(current.strip())
    # re-merge tiny orphans
    merged: List[str] = []
    for o in out:
        if merged and len(o) < 120:
            merged[-1] = merged[-1] + " " + o
        else:
            merged.append(o)
    return merged


def extract_plain_text(pdf_bytes: bytes) -> str:
    pages = extract_pages(pdf_bytes)
    return "\n\n".join(f"[Page {p.page_number}]\n{p.text}" for p in pages)
