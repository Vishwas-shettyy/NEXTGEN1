"""Wizard step ③: publish a confirmed review as a listing (supplier) or requirement (buyer).

POST /listings · GET /listings/mine · POST /requirements · GET /requirements/mine · GET /materials

Evidence is never taken from the client. For each submitted value the server looks in the document's
stored, already-verified extraction: if the same value is there, its evidence + page are kept; if the
user typed or changed it, evidence is stored as null (= "entered by the company", not from the PDF).
"""

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_role
from app.errors import ApiError
from app.models import Document, Listing, Requirement, User
from app.schemas import (
    ListingIn,
    ListingOut,
    MaterialOut,
    PropertyIn,
    RequirementIn,
    RequirementOut,
    StoredHazard,
    StoredProperty,
    StoredThreshold,
    ThresholdIn,
)
from app.services import matching
from app.services.extract import load_materials

router = APIRouter(tags=["publish"])

_supplier = require_role("supplier")
_buyer = require_role("buyer")


@router.get("/materials", response_model=list[MaterialOut])
def materials() -> list[MaterialOut]:
    """Public: the closed list of materials (materials_reference.json) for the wizard dropdown."""
    return [MaterialOut(id=m["id"], name=m["name"]) for m in load_materials()]


def _material_name(material_id: str) -> str:
    for m in load_materials():
        if m["id"] == material_id:
            return str(m["name"])
    raise ApiError(422, "unknown_material", "Please choose the material from the list.")


def _own_document(db: Session, user: User, document_id: int, kind: str) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.user_id != user.id or doc.kind != kind:
        raise ApiError(404, "document_not_found", "We couldn't find that document. Please upload it again.")
    return doc


def _same_number(a: Any, b: float) -> bool:
    return isinstance(a, (int, float)) and not isinstance(a, bool) and abs(float(a) - b) < 1e-9


def _norm_param(s: str | None) -> str:
    return " ".join((s or "").lower().split())


def _with_evidence(rows: list[PropertyIn], extracted: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Attach evidence from verified extracted rows when param/value/unit (and op) are unchanged."""
    pool = list(extracted or [])
    out: list[dict[str, Any]] = []
    for row in rows:
        op = row.op if isinstance(row, ThresholdIn) else None
        hit = next(
            (
                e
                for e in pool
                if e.get("verified")
                and _norm_param(e.get("param")) == _norm_param(row.param)
                and _same_number(e.get("value"), row.value)
                and _norm_param(e.get("unit")) == _norm_param(row.unit)
                and (op is None or e.get("op") == op)
            ),
            None,
        )
        if hit is not None:
            pool.remove(hit)  # one extracted row backs at most one submitted row
        item: dict[str, Any] = {
            "param": row.param.strip(),
            "value": row.value,
            "unit": row.unit.strip() if row.unit and row.unit.strip() else None,
            "evidence": hit["evidence"] if hit else None,
            "page": hit["page"] if hit else None,
        }
        if op is not None:
            item["op"] = op
        out.append(item)
    return out


def _fields(doc: Document) -> dict[str, Any]:
    extraction = doc.extraction if isinstance(doc.extraction, dict) else {}
    fields = extraction.get("fields")
    return fields if isinstance(fields, dict) else {}


def _num(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


def listing_out(listing: Listing, filename: str | None) -> ListingOut:
    return ListingOut(
        id=listing.id,
        document_id=listing.document_id,
        material_id=listing.material_id,
        material_name=listing.material_name,
        quantity_tpm=_num(listing.quantity_tpm),
        price_per_t=_num(listing.price_per_t),
        properties=[StoredProperty(**p) for p in listing.properties or []],
        hazards=[StoredHazard(**h) for h in listing.hazards or []],
        status=listing.status or "draft",
        filename=filename,
    )


def requirement_out(req: Requirement, filename: str | None) -> RequirementOut:
    return RequirementOut(
        id=req.id,
        document_id=req.document_id,
        material_id=req.material_id,
        material_name=req.material_name,
        quantity_tpm=_num(req.quantity_tpm),
        max_delivered_price_per_t=_num(req.max_delivered_price_per_t),
        duration_months=req.duration_months,
        thresholds=[StoredThreshold(**t) for t in req.thresholds or []],
        status=req.status or "draft",
        filename=filename,
    )


@router.post("/listings", response_model=ListingOut, status_code=201)
def publish_listing(
    body: ListingIn,
    background_tasks: BackgroundTasks,
    user: User = Depends(_supplier),
    db: Session = Depends(get_db),
) -> ListingOut:
    doc = _own_document(db, user, body.document_id, "supplier_sds")
    if db.execute(select(Listing.id).where(Listing.document_id == doc.id)).first():
        raise ApiError(409, "already_published", "This document is already published.")
    fields = _fields(doc)
    hazards = [
        {k: h.get(k) for k in ("code", "text", "evidence", "page")}
        for h in fields.get("hazards") or []
        if isinstance(h, dict) and h.get("verified")
    ]
    listing = Listing(
        company_id=user.company_id,
        document_id=doc.id,
        material_id=body.material_id,
        material_name=_material_name(body.material_id),
        quantity_tpm=Decimal(str(body.quantity_tpm)),
        price_per_t=Decimal(str(body.price_per_t)),
        properties=_with_evidence(list(body.properties), fields.get("properties")),
        hazards=hazards,
        source="pdf",
        status="published",
    )
    db.add(listing)
    db.commit()
    background_tasks.add_task(matching.run_in_background, "listing", listing.id)  # CODE.md §6
    return listing_out(listing, doc.filename)


@router.get("/listings/mine", response_model=list[ListingOut])
def my_listings(user: User = Depends(_supplier), db: Session = Depends(get_db)) -> list[ListingOut]:
    rows = db.execute(
        select(Listing, Document.filename)
        .outerjoin(Document, Document.id == Listing.document_id)
        .where(Listing.company_id == user.company_id)
        .order_by(Listing.id.desc())
    ).all()
    return [listing_out(listing, filename) for listing, filename in rows]


@router.post("/requirements", response_model=RequirementOut, status_code=201)
def publish_requirement(
    body: RequirementIn,
    background_tasks: BackgroundTasks,
    user: User = Depends(_buyer),
    db: Session = Depends(get_db),
) -> RequirementOut:
    doc = _own_document(db, user, body.document_id, "buyer_requirement")
    if db.execute(select(Requirement.id).where(Requirement.document_id == doc.id)).first():
        raise ApiError(409, "already_published", "This document is already published.")
    fields = _fields(doc)
    req = Requirement(
        company_id=user.company_id,
        document_id=doc.id,
        material_id=body.material_id,
        material_name=_material_name(body.material_id),
        quantity_tpm=Decimal(str(body.quantity_tpm)),
        max_delivered_price_per_t=Decimal(str(body.max_delivered_price_per_t)),
        duration_months=body.duration_months,
        thresholds=_with_evidence(list(body.thresholds), fields.get("thresholds")),
        source="pdf",
        status="published",
    )
    db.add(req)
    db.commit()
    background_tasks.add_task(matching.run_in_background, "requirement", req.id)  # CODE.md §6
    return requirement_out(req, doc.filename)


@router.get("/requirements/mine", response_model=list[RequirementOut])
def my_requirements(user: User = Depends(_buyer), db: Session = Depends(get_db)) -> list[RequirementOut]:
    rows = db.execute(
        select(Requirement, Document.filename)
        .outerjoin(Document, Document.id == Requirement.document_id)
        .where(Requirement.company_id == user.company_id)
        .order_by(Requirement.id.desc())
    ).all()
    return [requirement_out(req, filename) for req, filename in rows]
