"""Seed companies + one user per facility from facilities.json (CODE.md §4).

Usage (from backend/):
    python -m app.data.seed                       # companies + users only
    python -m app.data.seed --with-team-listings  # + listings/requirements (source='team_input')

Idempotent: companies are upserted by facility_code, users by username, and team listings
are only created for a company that has none with source='team_input'.

ASSUMPTION (NOT VERIFIED): facilities.json was not available when this was written. The field
names below are guessed from CODE.md §3/§4. The loader checks every field it needs and stops
with a clear message listing what's missing, so a mismatch is caught before anything is
written. Adjust FIELD_* constants to the real file.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.deps import hash_password
from app.models import Company, Listing, Requirement, User
from app.services.matching import match_all

DATA_DIR = Path(__file__).resolve().parent
FACILITIES_FILE = DATA_DIR / "facilities.json"
MATERIALS_FILE = DATA_DIR / "materials_reference.json"

# --- ASSUMED facilities.json field names (see module docstring) ---------------------------
FIELD_ID = "id"  # 'FAC-01'
FIELD_NAME = "name"
FIELD_SECTOR = "sector"
FIELD_BELT = "industrial_belt"
FIELD_LAT = "lat"
FIELD_LON = "lon"
FIELD_ROLE = "role"  # supplier | buyer | both
FIELD_SUPPLIES = "supplies"  # [{material_id, quantity_tpm, price_per_t, tier?}]
FIELD_DEMANDS = "demands"  # [{material_id, quantity_tpm, max_delivered_price_per_t}]
REQUIRED_FIELDS = (FIELD_ID, FIELD_NAME, FIELD_LAT, FIELD_LON, FIELD_ROLE)
VALID_ROLES = {"supplier", "buyer", "both"}


class SeedError(Exception):
    pass


def load_facilities(path: Path = FACILITIES_FILE) -> list[dict[str, Any]]:
    if not path.exists():
        raise SeedError(
            f"{path} not found. Copy the team's GIS file there (CODE.md §2: data/facilities.json)."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    facilities = raw.get("facilities") if isinstance(raw, dict) else raw
    if not isinstance(facilities, list) or not facilities:
        raise SeedError("facilities.json must be a non-empty list (or {\"facilities\": [...]}).")
    problems: list[str] = []
    for i, fac in enumerate(facilities):
        missing = [f for f in REQUIRED_FIELDS if fac.get(f) in (None, "")]
        if missing:
            problems.append(f"facility #{i} ({fac.get(FIELD_ID, '?')}): missing {', '.join(missing)}")
        elif fac[FIELD_ROLE] not in VALID_ROLES:
            problems.append(f"{fac[FIELD_ID]}: role {fac[FIELD_ROLE]!r} is not one of {sorted(VALID_ROLES)}")
    if problems:
        raise SeedError("facilities.json does not match the expected fields:\n  " + "\n  ".join(problems))
    return facilities


def load_material_names(path: Path = MATERIALS_FILE) -> dict[str, str]:
    return {m["id"]: m["name"] for m in json.loads(path.read_text(encoding="utf-8"))}


def _material(item: dict[str, Any], names: dict[str, str], where: str) -> tuple[str, str]:
    material_id = item.get("material_id")
    if material_id not in names:
        raise SeedError(f"{where}: material_id {material_id!r} is not in materials_reference.json")
    return material_id, item.get("material_name") or names[material_id]


def seed(db: Session, facilities: list[dict[str, Any]], password: str, with_team_listings: bool) -> None:
    names = load_material_names() if with_team_listings else {}
    password_hash = hash_password(password)

    for fac in facilities:
        code = str(fac[FIELD_ID]).upper()
        location = f"SRID=4326;POINT({float(fac[FIELD_LON])} {float(fac[FIELD_LAT])})"
        company = db.execute(select(Company).where(Company.facility_code == code)).scalar_one_or_none()
        if company is None:
            company = Company(facility_code=code, name=fac[FIELD_NAME], location=location)
            db.add(company)
        company.name = fac[FIELD_NAME]
        company.sector = fac.get(FIELD_SECTOR)
        company.industrial_belt = fac.get(FIELD_BELT)
        company.location = location
        db.flush()

        username = code.lower()
        user = db.execute(select(User).where(User.company_id == company.id)).scalars().first()
        if user is None:
            db.add(User(company_id=company.id, username=username, password_hash=password_hash, role=fac[FIELD_ROLE]))
        elif user.accepted_terms_at is None:
            # Not claimed yet: keep the seed account in sync with the file + SEED_PASSWORD.
            user.role = fac[FIELD_ROLE]
            user.password_hash = password_hash

        if not with_team_listings:
            continue
        has_team = db.execute(
            select(Listing.id).where(Listing.company_id == company.id, Listing.source == "team_input")
        ).first() or db.execute(
            select(Requirement.id).where(Requirement.company_id == company.id, Requirement.source == "team_input")
        ).first()
        if has_team:
            continue
        for item in fac.get(FIELD_SUPPLIES) or []:
            material_id, material_name = _material(item, names, f"{code} supplies")
            db.add(Listing(
                company_id=company.id, material_id=material_id, material_name=material_name,
                quantity_tpm=item.get("quantity_tpm"), price_per_t=item.get("price_per_t"),
                tier=item.get("tier") or "TIER_1_DIRECT", source="team_input", status="published",
            ))
        for item in fac.get(FIELD_DEMANDS) or []:
            material_id, material_name = _material(item, names, f"{code} demands")
            db.add(Requirement(
                company_id=company.id, material_id=material_id, material_name=material_name,
                quantity_tpm=item.get("quantity_tpm"),
                max_delivered_price_per_t=item.get("max_delivered_price_per_t"),
                source="team_input", status="published",
            ))
    db.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed SymbioMatch facilities.")
    parser.add_argument("--with-team-listings", action="store_true")
    args = parser.parse_args()
    try:
        facilities = load_facilities()
    except SeedError as exc:
        print(f"Seed stopped: {exc}", file=sys.stderr)
        return 1
    init_db()
    with SessionLocal() as db:
        try:
            seed(db, facilities, get_settings().seed_password, args.with_team_listings)
        except SeedError as exc:
            db.rollback()
            print(f"Seed stopped: {exc}", file=sys.stderr)
            return 1
        if args.with_team_listings:
            print(f"Matched {match_all(db)} listing/requirement pairs")
        print(
            f"Seeded: {db.query(Company).count()} companies, {db.query(User).count()} users, "
            f"{db.query(Listing).count()} listings, {db.query(Requirement).count()} requirements"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
