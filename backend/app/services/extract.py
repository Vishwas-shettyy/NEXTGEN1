"""LLM field extraction (CODE.md §5.2): prompts, allowed materials, keyword-prioritised truncation.

The LLM only PROPOSES values. Nothing here is returned to a user without passing services/verify.py.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.services.llm_client import LlmJsonResult, complete_json
from app.services.pdf_text import PdfText

Kind = Literal["supplier_sds", "buyer_requirement"]

MATERIALS_FILE = Path(__file__).resolve().parents[1] / "data" / "materials_reference.json"
MAX_DOC_CHARS = 12_000
# CODE.md §5.2: prioritise lines containing these (case-insensitive) when the PDF is long.
PRIORITY_KEYWORDS = (
    "composition", "%", "sio2", "loi", "moisture", "hazard", "h3", "quantity", "tonnes", "price", "₹", "rs",
)


# ---------- Pydantic schemas for the LLM answer (CODE.md §5.2) ----------
class EvidencedStr(BaseModel):
    value: str | None = None
    evidence: str | None = None
    page: int | None = None


class EvidencedNumber(BaseModel):
    value: float | None = None
    evidence: str | None = None
    page: int | None = None


class Property(BaseModel):
    param: str
    value: float
    unit: str | None = None
    evidence: str
    page: int


class Hazard(BaseModel):
    code: str | None = None
    text: str
    evidence: str
    page: int


class Threshold(BaseModel):
    param: str
    op: Literal["<=", ">=", "="]
    value: float
    unit: str | None = None
    evidence: str
    page: int


class SupplierExtraction(BaseModel):
    material_id: str
    material_name: EvidencedStr
    quantity_tpm: EvidencedNumber
    price_per_t: EvidencedNumber
    properties: list[Property] = []
    hazards: list[Hazard] = []


class BuyerExtraction(BaseModel):
    material_id: str
    material_name: EvidencedStr
    quantity_tpm: EvidencedNumber
    max_delivered_price_per_t: EvidencedNumber
    duration_months: EvidencedNumber
    thresholds: list[Threshold] = []


SCHEMAS: dict[str, type[BaseModel]] = {"supplier_sds": SupplierExtraction, "buyer_requirement": BuyerExtraction}


# ---------- Allowed materials ----------
@lru_cache
def load_materials() -> tuple[dict[str, Any], ...]:
    return tuple(json.loads(MATERIALS_FILE.read_text(encoding="utf-8")))


def allowed_material_ids() -> frozenset[str]:
    return frozenset(m["id"] for m in load_materials())


def allowed_materials_text() -> str:
    return "\n".join(f'  {m["id"]} = {m["name"]} (also called: {", ".join(m["synonyms"])})' for m in load_materials())


# ---------- Prompts (CODE.md §5.2) ----------
_RULES = """Return JSON only, matching the schema. Rules:
- Only extract values that are written in the DOCUMENT TEXT.
- For EVERY value, copy the exact supporting text into "evidence" (max 200 chars) and give its page number.
- If a value is not in the document, use null. Never estimate, convert or invent values.
- material_id must be one of:
{allowed}
  or "unknown".
- Do not judge safety or suitability."""

_SUPPLIER_INTRO = (
    "You extract data from an industrial by-product document (SDS, test report or certificate of analysis)."
)
_BUYER_INTRO = "You extract data from an industrial buyer's material requirement document (spec sheet or purchase requirement)."

_SUPPLIER_SCHEMA = """SCHEMA:
{ "material_id": str, "material_name": {"value": str|null, "evidence": str|null, "page": int|null},
  "quantity_tpm": {"value": number|null, "evidence":..., "page":...},
  "price_per_t": {"value": number|null, "evidence":..., "page":...},
  "properties": [{"param": str, "value": number, "unit": str|null, "evidence": str, "page": int}],
  "hazards": [{"code": str|null, "text": str, "evidence": str, "page": int}] }"""

_BUYER_SCHEMA = """SCHEMA:
{ "material_id": str, "material_name": {"value": str|null, "evidence": str|null, "page": int|null},
  "quantity_tpm": {"value": number|null, "evidence":..., "page":...},
  "max_delivered_price_per_t": {"value": number|null, "evidence":..., "page":...},
  "duration_months": {"value": number|null, "evidence":..., "page":...},
  "thresholds": [{"param": str, "op": "<="|">="|"=", "value": number, "unit": str|null, "evidence": str, "page": int}] }"""


def system_prompt(kind: Kind) -> str:
    intro = _SUPPLIER_INTRO if kind == "supplier_sds" else _BUYER_INTRO
    schema = _SUPPLIER_SCHEMA if kind == "supplier_sds" else _BUYER_SCHEMA
    return f"{intro}\n{_RULES.format(allowed=allowed_materials_text())}\n{schema}"


def _is_priority(line: str) -> bool:
    low = line.lower()
    return any(k in low for k in PRIORITY_KEYWORDS)


def document_text(pdf: PdfText, max_chars: int = MAX_DOC_CHARS) -> str:
    """Page-tagged text: one "[pN] ..." line per PDF line. If it is too long, keep lines with the
    priority keywords first, then fill with the rest, and output the kept lines in reading order."""
    tagged = [(p["page"], i, f"[p{p['page']}] {line}") for p in pdf.pages for i, line in enumerate(p["lines"])]
    full = "\n".join(t for _, _, t in tagged)
    if len(full) <= max_chars:
        return full
    budget = max_chars
    keep: set[tuple[int, int]] = set()
    for pass_priority in (True, False):
        for page, i, text in tagged:
            if (page, i) in keep or _is_priority(text) != pass_priority:
                continue
            cost = len(text) + 1
            if cost <= budget:
                keep.add((page, i))
                budget -= cost
    return "\n".join(t for page, i, t in tagged if (page, i) in keep)


def user_prompt(pdf: PdfText) -> str:
    return f"DOCUMENT TEXT (page-tagged):\n{document_text(pdf)}"


def run_extraction(pdf: PdfText, kind: Kind, *, db: Session, document_id: int | None) -> LlmJsonResult | None:
    """Ask the LLM for the fields. Returns None when no LLM is configured or the call fails."""
    return complete_json(system_prompt(kind), user_prompt(pdf), SCHEMAS[kind], db=db, document_id=document_id)
