"""Deterministic matching (CODE.md §6). No LLM anywhere in here.

Runs when a listing or requirement is published, against every opposite-side *published* item with the
same material_id, excluding the same company. Each pair is upserted into `matches`.

    distance  OSRM road km (fallback: straight line × 1.3, "approx")          services/routing.py
    cost      delivered = price + km × FREIGHT_RATE; headroom = max − delivered services/cost.py
    spec-fit  each buyer threshold vs the supplier property with the same (aliased) param
    score     spec 35 · price 25 · quantity 20 · distance 20; any does_not_meet → capped at 40
    reasons   plain English, written for the buyer's card

    python -m app.services.matching --all     # recompute every pair (e.g. after the seed)
"""

import argparse
import logging
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Company, Listing, Match, Requirement
from app.services.cost import delivered_per_t, headroom_per_t
from app.services.routing import Point, Route, road_route

log = logging.getLogger(__name__)

PUBLISHED = "published"
DISTANCE_ZERO_KM = 150.0  # distance points reach 0 at this many km
CAP_IF_NOT_MET = 40

Fit = Literal["meets", "does_not_meet", "missing"]

# ---------- Param aliases (CODE.md §6.4) ----------
# canonical key → other ways documents write it. Keys/aliases are compared after _norm_param().
PARAM_ALIASES: dict[str, tuple[str, ...]] = {
    "loi": ("loss on ignition", "ignition loss", "l o i"),
    "moisture": ("moisture content", "water content", "free moisture", "total moisture", "h2o"),
    "sio2": ("silica", "silicon dioxide"),
    "al2o3": ("alumina", "aluminium oxide", "aluminum oxide"),
    "fe2o3": ("iron oxide", "ferric oxide"),
    "cao": ("lime", "calcium oxide"),
    "mgo": ("magnesia", "magnesium oxide"),
    "so3": ("sulphur trioxide", "sulfur trioxide", "sulphate as so3", "sulfate as so3"),
    "sulphur": ("sulfur", "s", "total sulphur", "total sulfur"),
    "chloride": ("chlorides", "cl", "chlorine"),
    "ash": ("ash content", "total ash"),
    "gcv": ("gross calorific value", "calorific value", "cv", "heating value"),
    "fineness": ("blaine", "blaine fineness", "specific surface area", "specific surface"),
    "residue 45 micron": ("retained on 45 micron", "45 micron residue", "residue on 45 micron sieve"),
    "copper": ("cu", "copper content"),
    "ph": ("ph value",),
}

_NON_ALNUM = re.compile(r"[^a-z0-9%]+")


def _norm_param(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()  # SiO₂ → sio2
    s = re.sub(r"\(.*?\)", " ", s)  # "Moisture (%)" → "moisture"
    return _NON_ALNUM.sub(" ", s).replace("%", " ").strip()


_ALIAS_INDEX: dict[str, str] = {}
for _key, _aliases in PARAM_ALIASES.items():
    for _a in (_key, *_aliases):
        _ALIAS_INDEX[_norm_param(_a)] = _key


def canonical_param(s: str) -> str:
    n = _norm_param(s)
    return _ALIAS_INDEX.get(n, n)


def _norm_unit(u: Any) -> str:
    """'%', ' % ', 'wt %' stay distinct from 'ppm'; only case, spaces and dots are ignored."""
    return re.sub(r"[\s.]+", "", unicodedata.normalize("NFKC", u).lower()) if isinstance(u, str) else ""


def _unit_text(u: Any) -> str:
    return u.strip() if isinstance(u, str) and u.strip() else ""


# ---------- Number formatting for reasons (RULES.md §1.12) ----------
def inr(n: float) -> str:
    """Indian digit grouping: 120000 → 1,20,000. Rounded to whole rupees."""
    neg, n_int = n < 0, round(abs(n))
    s = str(n_int)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}", head[::-1]))[::-1] if head else ""
        s = f"{head},{tail}"
    return f"-₹{s}" if neg else f"₹{s}"


def _num(n: float) -> str:
    return f"{n:g}"


# ---------- Spec-fit ----------
def spec_fit(thresholds: list[dict[str, Any]], properties: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For each buyer threshold: meets / does_not_meet / missing (not in the supplier's document)."""
    by_param: dict[str, dict[str, Any]] = {}
    for p in properties or []:
        if isinstance(p, dict) and isinstance(p.get("param"), str) and isinstance(p.get("value"), (int, float)):
            by_param.setdefault(canonical_param(p["param"]), p)
    out: list[dict[str, Any]] = []
    for t in thresholds or []:
        if not isinstance(t, dict) or not isinstance(t.get("value"), (int, float)):
            continue
        prop = by_param.get(canonical_param(str(t.get("param", ""))))
        status: Fit
        note: str | None = None
        if prop is None:
            status = "missing"
        elif (
            _norm_unit(t.get("unit"))
            and _norm_unit(prop.get("unit"))
            and _norm_unit(t.get("unit")) != _norm_unit(prop.get("unit"))
        ):
            status, note = "missing", "different units"  # never compare 5 ppm with 5 %
        else:
            v, limit = float(prop["value"]), float(t["value"])
            ok = {"<=": v <= limit + 1e-9, ">=": v >= limit - 1e-9, "=": abs(v - limit) < 1e-9}.get(
                t.get("op", ""), False
            )
            status = "meets" if ok else "does_not_meet"
        out.append(
            {
                "param": t.get("param"),
                "op": t.get("op"),
                "required": float(t["value"]),
                "unit": t.get("unit"),
                "supplier_value": float(prop["value"]) if prop is not None else None,
                "supplier_unit": prop.get("unit") if prop is not None else None,
                "status": status,
                "note": note,
            }
        )
    return out


# ---------- Score + reasons ----------
@dataclass
class Scored:
    score: int
    reasons: list[str]


_OP_TEXT = {"<=": "at most", ">=": "at least", "=": "exactly"}


def score_and_reasons(
    *,
    material_name: str,
    fit: list[dict[str, Any]],
    route: Route,
    delivered: float | None,
    headroom: float | None,
    supply_tpm: float | None,
    need_tpm: float | None,
) -> Scored:
    total = len(fit)
    meets = sum(1 for f in fit if f["status"] == "meets")
    failed = [f for f in fit if f["status"] == "does_not_meet"]
    missing = total - meets - len(failed)

    spec_pts = 35 * (meets / total) if total else 35 * 0.5
    price_pts = 12.0 if headroom is None else (25.0 if headroom >= 0 else 0.0)
    if supply_tpm is not None and need_tpm and need_tpm > 0:
        qty_ratio: float | None = min(1.0, supply_tpm / need_tpm)
        qty_pts = 20 * qty_ratio
    else:
        qty_ratio, qty_pts = None, 10.0  # ASSUMPTION: unknown quantity → half points, like unknown price
    dist_pts = 20 * max(0.0, 1 - route.km / DISTANCE_ZERO_KM)
    score = round(spec_pts + price_pts + qty_pts + dist_pts)
    if failed:
        score = min(score, CAP_IF_NOT_MET)

    reasons = [f"Same material: {material_name}"]
    if total:
        line = f"Meets {meets} of {total} of your requirements"
        if missing:
            line += f" ({missing} not in the supplier's document)"
        reasons.append(line)
        for f in failed:
            unit = _unit_text(f["unit"])
            sup_unit = _unit_text(f["supplier_unit"]) or unit
            reasons.append(
                f"Does not meet {f['param']}: you need {_OP_TEXT.get(f['op'], f['op'])} {_num(f['required'])}"
                f"{' ' + unit if unit else ''}, supplier's document says {_num(f['supplier_value'])}"
                f"{' ' + sup_unit if sup_unit else ''}"
            )
    else:
        reasons.append("You have no quality limits to check")

    if delivered is None:
        reasons.append("Price not given, so the delivered cost is unknown")
    elif headroom is None:
        reasons.append(f"Estimated {inr(delivered)}/t delivered")
    elif headroom >= 0:
        reasons.append(f"Estimated {inr(delivered)}/t delivered, {inr(headroom)} below your max")
    else:
        reasons.append(f"Estimated {inr(delivered)}/t delivered, {inr(-headroom)} above your max")

    if qty_ratio is not None:
        reasons.append(f"Covers {round(qty_ratio * 100)}% of your monthly need")
    reasons.append(
        f"{_num(round(route.km))} km by road"
        if route.method == "osrm"
        else f"About {_num(round(route.km))} km (approximate distance)"
    )
    return Scored(score=score, reasons=reasons)


# ---------- Pairs + upsert ----------
def _f(v: Decimal | float | None) -> float | None:
    return float(v) if v is not None else None


def _company_point(db: Session, company_id: int | None) -> Point | None:
    if company_id is None:
        return None
    geom = cast(Company.location, Geometry)
    row = db.execute(select(func.ST_Y(geom), func.ST_X(geom)).where(Company.id == company_id)).first()
    return (float(row[0]), float(row[1])) if row else None


def compute_pair(db: Session, listing: Listing, req: Requirement) -> dict[str, Any] | None:
    a, b = _company_point(db, listing.company_id), _company_point(db, req.company_id)
    if a is None or b is None:
        return None
    rate = get_settings().freight_rate
    route = road_route(a, b)
    delivered = delivered_per_t(_f(listing.price_per_t), route.km, rate)
    headroom = headroom_per_t(_f(req.max_delivered_price_per_t), delivered)
    fit = spec_fit(req.thresholds or [], listing.properties or [])
    scored = score_and_reasons(
        material_name=req.material_name,
        fit=fit,
        route=route,
        delivered=delivered,
        headroom=headroom,
        supply_tpm=_f(listing.quantity_tpm),
        need_tpm=_f(req.quantity_tpm),
    )
    return {
        "listing_id": listing.id,
        "requirement_id": req.id,
        "road_km": route.km,
        "duration_min": route.minutes,
        "distance_method": route.method,
        "freight_rate": rate,
        "delivered_per_t": delivered,
        "headroom_per_t": headroom,
        "spec_fit": fit,
        "score": scored.score,
        "reasons": scored.reasons,
    }


def _upsert(db: Session, row: dict[str, Any]) -> None:
    stmt = insert(Match).values(**row)
    update = {k: stmt.excluded[k] for k in row if k not in ("listing_id", "requirement_id")}
    db.execute(stmt.on_conflict_do_update(index_elements=["listing_id", "requirement_id"], set_=update))


def match_listing(db: Session, listing_id: int) -> int:
    listing = db.get(Listing, listing_id)
    if listing is None or listing.status != PUBLISHED:
        return 0
    reqs = db.execute(
        select(Requirement).where(
            Requirement.status == PUBLISHED,
            Requirement.material_id == listing.material_id,
            Requirement.company_id != listing.company_id,
        )
    ).scalars()
    return _run(db, [(listing, r) for r in reqs])


def match_requirement(db: Session, requirement_id: int) -> int:
    req = db.get(Requirement, requirement_id)
    if req is None or req.status != PUBLISHED:
        return 0
    listings = db.execute(
        select(Listing).where(
            Listing.status == PUBLISHED,
            Listing.material_id == req.material_id,
            Listing.company_id != req.company_id,
        )
    ).scalars()
    return _run(db, [(lst, req) for lst in listings])


def _run(db: Session, pairs: list[tuple[Listing, Requirement]]) -> int:
    n = 0
    for listing, req in pairs:
        row = compute_pair(db, listing, req)
        if row is not None:
            _upsert(db, row)
            n += 1
    db.commit()
    return n


def match_all(db: Session) -> int:
    ids = db.execute(select(Listing.id).where(Listing.status == PUBLISHED)).scalars().all()
    return sum(match_listing(db, i) for i in ids)


def run_in_background(kind: Literal["listing", "requirement"], item_id: int) -> None:
    """BackgroundTasks entry point: own DB session; a failure is logged, never shown as a crash."""
    with SessionLocal() as db:
        try:
            n = match_listing(db, item_id) if kind == "listing" else match_requirement(db, item_id)
            log.info("matching %s %s: %d pairs", kind, item_id, n)
        except Exception:
            db.rollback()
            log.exception("matching failed for %s %s", kind, item_id)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recompute matches.")
    parser.add_argument("--all", action="store_true", required=True)
    parser.parse_args()
    with SessionLocal() as db:
        print(f"Matched {match_all(db)} pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
