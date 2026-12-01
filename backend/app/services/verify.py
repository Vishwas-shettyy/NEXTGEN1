"""Evidence verification: the anti-hallucination gate (CODE.md §5.3, RULES.md §3).

    norm(s) = lowercase, collapse whitespace, unify unicode dashes/subscripts (SiO₂→sio2), strip "*"
    for each extracted field with a value:
        1. evidence must be non-empty
        2. norm(evidence) must be a substring of norm(full text of the stated page)
           (fallback: of the full document; then record the page where it was found)
        3. for numeric values: the number (allowing "58", "58.0", "58,000" formats) must appear inside the evidence
        4. material_id must be in the allowed list, else "unknown"
        pass → keep, with verified=true
        fail → drop the value, add to dropped_fields with the reason
    Return {fields, dropped_fields, coverage: kept/total}

Nothing the LLM proposed leaves this module unless it passed. Dropped values are NOT echoed back
(dropped_fields only names the field and the reason); the raw LLM answer stays in ai_logs.
"""

import re
import unicodedata
from collections.abc import Collection
from typing import Any, Literal

from app.services.pdf_text import PdfText

Kind = Literal["supplier_sds", "buyer_requirement"]

# Scalar evidenced fields per document kind ({"value", "evidence", "page"} objects).
SCALAR_FIELDS: dict[str, tuple[str, ...]] = {
    "supplier_sds": ("material_name", "quantity_tpm", "price_per_t"),
    "buyer_requirement": ("material_name", "quantity_tpm", "max_delivered_price_per_t", "duration_months"),
}
NUMERIC_SCALARS = {"quantity_tpm", "price_per_t", "max_delivered_price_per_t", "duration_months"}
# List fields per kind, and which key holds the item's value.
LIST_FIELDS: dict[str, dict[str, str]] = {
    "supplier_sds": {"properties": "value", "hazards": "text"},
    "buyer_requirement": {"thresholds": "value"},
}
NUMERIC_LIST_FIELDS = {"properties", "thresholds"}

DropReason = Literal["missing_evidence", "evidence_not_found", "number_not_in_evidence", "invalid_format"]

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−﹘﹣－"), "-")
_WS = re.compile(r"\s+")
_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")


def norm(s: str) -> str:
    # NFKC maps subscript/superscript digits to plain digits (SiO₂ → SiO2) and full-width forms to ASCII.
    s = unicodedata.normalize("NFKC", s).translate(_DASHES).replace("*", "")
    return _WS.sub(" ", s).strip().lower()


def numbers_in(text: str) -> list[float]:
    """Signed numbers written in `text`, accepting 58 / 58.0 / 58,000 / 1,20,000.

    - A number glued to a preceding letter, digit or dot is not a value ("SiO2", "H350" → nothing).
    - A "-" right before a number is a minus sign, unless it follows a letter/digit ("55-60" is a range → 55, 60).
    """
    s = norm(text)
    found: list[float] = []
    for m in _DIGITS.finditer(s):
        start = m.start()
        prev = s[start - 1] if start > 0 else ""
        if prev.isalnum() or prev == ".":
            continue
        negative = prev == "-" and not (start > 1 and s[start - 2].isalnum())
        digits = m.group(0).rstrip(",").replace(",", "")
        try:
            number = float(digits)
        except ValueError:
            continue
        found.append(-number if negative else number)
    return found


def number_in_evidence(value: float, evidence: str) -> bool:
    return any(abs(n - value) < 1e-9 for n in numbers_in(evidence))


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _find_page(pdf: PdfText, evidence_norm: str, stated_page: Any) -> int | None:
    if isinstance(stated_page, int) and not isinstance(stated_page, bool):
        text = pdf.page_text(stated_page)
        if text is not None and evidence_norm in norm(text):
            return stated_page
    for p in pdf.pages:  # fallback: the whole document, record where it was found
        if evidence_norm in norm("\n".join(p["lines"])):
            return int(p["page"])
    return None


def _check(pdf: PdfText, value: Any, evidence: Any, page: Any, numeric: bool) -> tuple[int | None, DropReason | None]:
    """Steps 1–3 for one value. Returns (found_page, None) on pass or (None, reason) on fail."""
    if not isinstance(evidence, str) or not norm(evidence):
        return None, "missing_evidence"
    if numeric:
        number = _as_number(value)
        if number is None:
            return None, "invalid_format"
    elif not isinstance(value, str) or not value.strip():
        return None, "invalid_format"
    found_page = _find_page(pdf, norm(evidence), page)
    if found_page is None:
        return None, "evidence_not_found"
    if numeric and not number_in_evidence(number, evidence):  # type: ignore[arg-type]
        return None, "number_not_in_evidence"
    return found_page, None


def _missing() -> dict[str, Any]:
    return {"value": None, "evidence": None, "page": None, "verified": False}


def verify_extraction(data: dict[str, Any] | None, pdf: PdfText, kind: Kind, allowed_ids: Collection[str]) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    fields: dict[str, Any] = {}
    dropped: list[dict[str, str]] = []
    total = kept = 0

    # 4. closed-set material id
    material_id = data.get("material_id")
    fields["material_id"] = material_id if isinstance(material_id, str) and material_id in allowed_ids else "unknown"

    for name in SCALAR_FIELDS[kind]:
        item = data.get(name)
        if not isinstance(item, dict) or item.get("value") is None:
            fields[name] = _missing()  # missing = missing: the user types it
            continue
        total += 1
        page, reason = _check(pdf, item.get("value"), item.get("evidence"), item.get("page"), name in NUMERIC_SCALARS)
        if reason:
            fields[name] = _missing()
            dropped.append({"field": name, "reason": reason})
            continue
        kept += 1
        value = item["value"].strip() if isinstance(item["value"], str) else _as_number(item["value"])
        if name == "duration_months" and value is not None:
            value = int(value) if float(value).is_integer() else value
        fields[name] = {"value": value, "evidence": item["evidence"].strip(), "page": page, "verified": True}

    for list_name, value_key in LIST_FIELDS[kind].items():
        items = data.get(list_name)
        out: list[dict[str, Any]] = []
        for i, item in enumerate(items if isinstance(items, list) else []):
            label = f"{list_name}[{i}]"
            if not isinstance(item, dict):
                total += 1
                dropped.append({"field": label, "reason": "invalid_format"})
                continue
            if item.get(value_key) is None:
                continue
            total += 1
            numeric = list_name in NUMERIC_LIST_FIELDS
            page, reason = _check(pdf, item.get(value_key), item.get("evidence"), item.get("page"), numeric)
            if not reason and numeric and not (isinstance(item.get("param"), str) and item["param"].strip()):
                reason = "invalid_format"
            if not reason and list_name == "thresholds" and item.get("op") not in ("<=", ">=", "="):
                reason = "invalid_format"
            if reason:
                dropped.append({"field": label, "reason": reason})
                continue
            kept += 1
            out.append(_clean_item(list_name, item, page))
        fields[list_name] = out

    return {"fields": fields, "dropped_fields": dropped, "coverage": round(kept / total, 3) if total else 0.0}


def _clean_item(list_name: str, item: dict[str, Any], page: int | None) -> dict[str, Any]:
    def opt_str(key: str) -> str | None:
        v = item.get(key)
        return v.strip() if isinstance(v, str) and v.strip() else None

    base = {"evidence": item["evidence"].strip(), "page": page, "verified": True}
    if list_name == "hazards":
        return {"code": opt_str("code"), "text": item["text"].strip(), **base}
    cleaned = {"param": item["param"].strip(), "value": _as_number(item["value"]), "unit": opt_str("unit"), **base}
    if list_name == "thresholds":
        cleaned = {"param": cleaned["param"], "op": item["op"], **{k: v for k, v in cleaned.items() if k != "param"}}
    return cleaned


def empty_extraction(kind: Kind) -> dict[str, Any]:
    """The shape the review screen expects when nothing could be extracted (scanned PDF / no LLM)."""
    return verify_extraction(None, PdfText(page_count=0, pages=[], text_extracted=False), kind, ())
