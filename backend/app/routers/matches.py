"""GET /matches/mine: recommendation cards for the logged-in company (CODE.md §6, §8)."""

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.db import get_db
from app.deps import get_current_user
from app.models import Company, Listing, Match, Requirement, User
from app.schemas import MatchCardOut, OtherCompany, SpecFitItem
from app.services.matching import inr

router = APIRouter(tags=["matches"])


def _f(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


def _supplier_reasons(m: Match, listing: Listing, req: Requirement) -> list[str]:
    """The supplier's view: no buyer max price or headroom (private to the buyer)."""
    fit: list[dict[str, Any]] = m.spec_fit or []
    out = [f"Needs your material: {req.material_name}"]
    if fit:
        meets = sum(1 for f in fit if f.get("status") == "meets")
        line = f"Your document meets {meets} of {len(fit)} of their requirements"
        missing = sum(1 for f in fit if f.get("status") == "missing")
        if missing:
            line += f" ({missing} not in your document)"
        out.append(line)
        out += [f"Does not meet their limit for {f['param']}" for f in fit if f.get("status") == "does_not_meet"]
    if req.quantity_tpm is not None:
        out.append(f"Needs {float(req.quantity_tpm):g} t/month")
    if m.delivered_per_t is not None:
        out.append(f"Estimated {inr(float(m.delivered_per_t))}/t delivered to them (your price + transport)")
    if m.road_km is not None:
        km = round(float(m.road_km))
        out.append(f"{km} km by road" if m.distance_method == "osrm" else f"About {km} km (approximate distance)")
    return out


@router.get("/matches/mine", response_model=list[MatchCardOut])
def my_matches(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[MatchCardOut]:
    supplier_co, buyer_co = aliased(Company), aliased(Company)
    base = (
        select(Match, Listing, Requirement, supplier_co, buyer_co)
        .join(Listing, Listing.id == Match.listing_id)
        .join(Requirement, Requirement.id == Match.requirement_id)
        .join(supplier_co, supplier_co.id == Listing.company_id)
        .join(buyer_co, buyer_co.id == Requirement.company_id)
        .where(Listing.status == "published", Requirement.status == "published")
    )
    cards: list[MatchCardOut] = []
    if user.role in ("buyer", "both"):
        for m, lst, req, sup, _ in db.execute(base.where(Requirement.company_id == user.company_id)).all():
            cards.append(_card(m, lst, req, sup, "buyer"))
    if user.role in ("supplier", "both"):
        for m, lst, req, _, buy in db.execute(base.where(Listing.company_id == user.company_id)).all():
            cards.append(_card(m, lst, req, buy, "supplier"))
    cards.sort(key=lambda c: (-c.score, c.match_id))
    return cards


def _card(m: Match, lst: Listing, req: Requirement, other: Company, perspective: str) -> MatchCardOut:
    buyer = perspective == "buyer"
    return MatchCardOut(
        match_id=m.id,
        perspective=perspective,  # type: ignore[arg-type]  # "buyer" | "supplier" by construction
        listing_id=lst.id,
        requirement_id=req.id,
        material_id=req.material_id,
        material_name=req.material_name,
        other_company=OtherCompany(id=other.id, name=other.name, industrial_belt=other.industrial_belt),
        score=m.score or 0,
        reasons=list(m.reasons or []) if buyer else _supplier_reasons(m, lst, req),
        spec_fit=[SpecFitItem(**f) for f in m.spec_fit or []],
        road_km=_f(m.road_km),
        duration_min=_f(m.duration_min),
        distance_method=m.distance_method,  # type: ignore[arg-type]  # written only by services/matching.py
        freight_rate=_f(m.freight_rate),
        price_per_t=_f(lst.price_per_t),
        delivered_per_t=_f(m.delivered_per_t),
        headroom_per_t=_f(m.headroom_per_t) if buyer else None,
        max_delivered_price_per_t=_f(req.max_delivered_price_per_t) if buyer else None,
        supply_tpm=_f(lst.quantity_tpm),
        need_tpm=_f(req.quantity_tpm),
        listing_source=lst.source,
        requirement_source=req.source,
    )
