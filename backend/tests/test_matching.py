"""services/matching.py + GET /matches/mine (CODE.md §6). OSRM is off in tests (approximate distance)."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Company, Listing, Match, Requirement
from app.services import routing
from app.services.matching import canonical_param, inr, match_listing, match_requirement, score_and_reasons, spec_fit
from tests.helpers import scanned_pdf
from tests.test_uploads import _upload

FLY_ASH = ("MAT-ASH-01", "Boiler fly ash")


# ---------- Pure functions ----------


def test_param_aliases() -> None:
    assert canonical_param("Loss on Ignition (%)") == canonical_param("LOI") == "loi"
    assert canonical_param("SiO₂") == canonical_param("Silica") == "sio2"
    assert canonical_param("Moisture content") == "moisture"


def test_spec_fit_le_ge_and_missing() -> None:
    props = [
        {"param": "LOI", "value": 4.2, "unit": "%"},
        {"param": "Silica", "value": 58, "unit": "%"},
        {"param": "Moisture", "value": 2.0, "unit": "%"},
    ]
    thresholds = [
        {"param": "Loss on ignition", "op": "<=", "value": 5, "unit": "%"},   # 4.2 ≤ 5 → meets
        {"param": "SiO2", "op": ">=", "value": 60, "unit": "%"},              # 58 ≥ 60 → no
        {"param": "Moisture content", "op": "<=", "value": 2, "unit": "%"},   # boundary → meets
        {"param": "Al2O3", "op": ">=", "value": 20, "unit": "%"},             # not in document
    ]
    status = [f["status"] for f in spec_fit(thresholds, props)]
    assert status == ["meets", "does_not_meet", "meets", "missing"]


def test_different_units_are_not_compared() -> None:
    fit = spec_fit([{"param": "Chloride", "op": "<=", "value": 500, "unit": "ppm"}],
                   [{"param": "Chloride", "value": 0.02, "unit": "%"}])
    assert fit[0]["status"] == "missing" and fit[0]["note"] == "different units"


def _route(km: float) -> routing.Route:
    return routing.Route(km=km, minutes=35, method="osrm")


def test_perfect_match_scores_100_with_plain_reasons() -> None:
    fit = spec_fit([{"param": "LOI", "op": "<=", "value": 5, "unit": "%"}], [{"param": "LOI", "value": 4, "unit": "%"}])
    s = score_and_reasons(material_name="Boiler fly ash", fit=fit, route=_route(0), delivered=489,
                          headroom=861, supply_tpm=600, need_tpm=500)
    assert s.score == 100
    assert s.reasons == [
        "Same material: Boiler fly ash",
        "Meets 1 of 1 of your requirements",
        "Estimated ₹489/t delivered, ₹861 below your max",
        "Covers 100% of your monthly need",
        "0 km by road",
    ]


def test_does_not_meet_caps_score_at_40() -> None:
    fit = spec_fit(
        [{"param": "LOI", "op": "<=", "value": 5, "unit": "%"}, {"param": "SiO2", "op": ">=", "value": 50, "unit": "%"}],
        [{"param": "LOI", "value": 6.2, "unit": "%"}, {"param": "SiO2", "value": 58, "unit": "%"}],
    )
    s = score_and_reasons(material_name="Boiler fly ash", fit=fit, route=_route(5), delivered=400,
                          headroom=900, supply_tpm=500, need_tpm=500)
    assert s.score == 40  # would be 17.5 + 25 + 20 + 19.3 ≈ 82 without the cap
    assert "Does not meet LOI: you need at most 5 %, supplier's document says 6.2 %" in s.reasons


def test_unknown_price_and_quantity_and_approx_distance() -> None:
    s = score_and_reasons(material_name="Steel scrap", fit=[], route=routing.Route(km=150, minutes=None, method="approx"),
                          delivered=None, headroom=None, supply_tpm=None, need_tpm=100)
    assert s.score == round(17.5 + 12 + 10 + 0)
    assert "Price not given, so the delivered cost is unknown" in s.reasons
    assert "About 150 km (approximate distance)" in s.reasons


def test_inr_indian_grouping() -> None:
    assert inr(120000) == "₹1,20,000"
    assert inr(489.4) == "₹489"
    assert inr(-1500) == "-₹1,500"


# ---------- Against the DB ----------


def _company(db, name: str, lat: float, lon: float) -> int:
    c = Company(name=name, location=f"SRID=4326;POINT({lon} {lat})")
    db.add(c)
    db.flush()
    return c.id


def _listing(db, company_id: int, material=FLY_ASH, **kw) -> int:
    lst = Listing(company_id=company_id, material_id=material[0], material_name=material[1], status="published",
                  quantity_tpm=kw.get("qty", 320), price_per_t=kw.get("price", 400), properties=kw.get("props", []))
    db.add(lst)
    db.flush()
    return lst.id


def _requirement(db, company_id: int, material=FLY_ASH, **kw) -> int:
    r = Requirement(company_id=company_id, material_id=material[0], material_name=material[1], status="published",
                    quantity_tpm=kw.get("qty", 500), max_delivered_price_per_t=kw.get("max", 1350),
                    thresholds=kw.get("thresholds", []))
    db.add(r)
    db.flush()
    return r.id


def test_same_material_only_and_same_company_excluded() -> None:
    with SessionLocal() as db:
        sup = _company(db, "Supplier A (test)", 11.0, 77.0)
        buyer = _company(db, "Buyer B (test)", 11.1, 77.1)
        lid = _listing(db, sup)
        r_ok = _requirement(db, buyer)
        _requirement(db, buyer, material=("MAT-MET-01", "Steel scrap"))  # other material
        _requirement(db, sup)  # same company as the listing
        db.commit()
        assert match_listing(db, lid) == 1
        assert db.execute(select(Match.requirement_id)).scalars().all() == [r_ok]


def test_unpublished_items_are_not_matched_and_rematch_upserts() -> None:
    with SessionLocal() as db:
        sup = _company(db, "S (test)", 11.0, 77.0)
        buyer = _company(db, "B (test)", 11.1, 77.1)
        lid = _listing(db, sup)
        rid = _requirement(db, buyer)
        paused = Listing(company_id=sup, material_id=FLY_ASH[0], material_name=FLY_ASH[1], status="paused")
        db.add(paused)
        db.commit()
        assert match_requirement(db, rid) == 1
        assert match_requirement(db, rid) == 1  # upsert: still one row
        assert db.execute(select(Match)).scalars().all()[0].listing_id == lid


def _signup(client: TestClient, username: str, role: str, lat: float, lon: float) -> None:
    r = client.post("/api/auth/signup", json={
        "username": username, "password": "pass-12345", "accepted_terms": True,
        "company_name": f"{username} Ltd (test)", "role": role, "lat": lat, "lon": lon})
    assert r.status_code == 201, r.text


def test_publish_triggers_matching_and_matches_mine_shows_both_sides(client: TestClient) -> None:
    _signup(client, "ash-seller", "supplier", 11.00, 77.00)
    doc = _upload(client, scanned_pdf()).json()["document_id"]
    assert client.post("/api/listings", json={
        "document_id": doc, "material_id": "MAT-ASH-01", "quantity_tpm": 320, "price_per_t": 400,
        "properties": [{"param": "LOI", "value": 4.2, "unit": "%"}]}).status_code == 201

    with TestClient(client.app) as buyer:
        _signup(buyer, "ash-buyer", "buyer", 11.10, 77.10)
        doc = _upload(buyer, scanned_pdf(), kind="buyer_requirement").json()["document_id"]
        assert buyer.post("/api/requirements", json={
            "document_id": doc, "material_id": "MAT-ASH-01", "quantity_tpm": 500,
            "max_delivered_price_per_t": 1350, "duration_months": 12,
            "thresholds": [{"param": "Loss on ignition", "op": "<=", "value": 5, "unit": "%"}]}).status_code == 201
        cards = buyer.get("/api/matches/mine").json()

    assert len(cards) == 1
    c = cards[0]
    assert c["perspective"] == "buyer" and c["other_company"]["name"] == "ash-seller Ltd (test)"
    assert c["distance_method"] == "approx" and c["road_km"] > 0
    assert c["delivered_per_t"] == round(400 + c["road_km"] * 4, 2)
    assert c["headroom_per_t"] == round(1350 - c["delivered_per_t"], 2)
    assert c["spec_fit"][0]["status"] == "meets"
    assert "Meets 1 of 1 of your requirements" in c["reasons"]

    s = client.get("/api/matches/mine").json()  # the supplier's view
    assert len(s) == 1 and s[0]["perspective"] == "supplier"
    assert s[0]["headroom_per_t"] is None and s[0]["max_delivered_price_per_t"] is None
    assert not any("max" in r for r in s[0]["reasons"])  # buyer's budget stays private


def test_matches_mine_requires_login(client: TestClient) -> None:
    assert client.get("/api/matches/mine").status_code == 401
