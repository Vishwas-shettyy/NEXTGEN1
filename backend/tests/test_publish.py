"""POST /listings and /requirements (wizard step ③), GET /…/mine and GET /materials. LLM mocked."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Listing, Requirement
from tests.helpers import make_pdf, scanned_pdf, supplier_pdf
from tests.test_uploads import LLM_ANSWER, _signup, _upload, mock_llm  # noqa: F401  (fixture re-export)

BUYER_LINES = [
    "TEST FIXTURE - Raw material specification",
    "Material: Fly ash for cement blending",
    "Monthly requirement: 500 tonnes",
    "Maximum delivered price: Rs 1,350 per tonne",
    "Contract duration: 12 months",
    "LOI: max 5 %",
]

BUYER_LLM_ANSWER = {
    "material_id": "MAT-ASH-01",
    "material_name": {"value": "Fly ash", "evidence": "Material: Fly ash for cement blending", "page": 1},
    "quantity_tpm": {"value": 500, "evidence": "Monthly requirement: 500 tonnes", "page": 1},
    "max_delivered_price_per_t": {"value": 1350, "evidence": "Maximum delivered price: Rs 1,350 per tonne", "page": 1},
    "duration_months": {"value": 12, "evidence": "Contract duration: 12 months", "page": 1},
    "thresholds": [{"param": "LOI", "op": "<=", "value": 5, "unit": "%", "evidence": "LOI: max 5 %", "page": 1}],
}


def _supplier_doc(client: TestClient, mock_llm) -> int:  # noqa: F811
    _signup(client, "ash-seller", "supplier")
    mock_llm(LLM_ANSWER)
    return _upload(client, supplier_pdf()).json()["document_id"]


def test_materials_lists_the_nine_reference_materials(client: TestClient) -> None:
    body = client.get("/api/materials").json()
    assert len(body) == 9
    assert {"id": "MAT-ASH-01", "name": "Boiler fly ash"} in body


def test_publish_listing_keeps_evidence_only_for_unchanged_values(client: TestClient, mock_llm) -> None:  # noqa: F811
    doc_id = _supplier_doc(client, mock_llm)
    r = client.post("/api/listings", json={
        "document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 320, "price_per_t": -150,
        "properties": [
            {"param": "SiO2", "value": 58, "unit": "%"},   # unchanged → evidence kept
            {"param": "LOI", "value": 4.2, "unit": "%"},   # not in the verified extraction → typed by user
            {"param": "Al2O3", "value": 27, "unit": "%"},  # was fabricated + dropped → no evidence
        ]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "published"
    assert body["material_name"] == "Boiler fly ash"
    assert body["price_per_t"] == -150  # negative = gate fee is allowed
    props = {p["param"]: p for p in body["properties"]}
    assert props["SiO2"]["evidence"] == "SiO2: 58.0 %" and props["SiO2"]["page"] == 1
    assert props["LOI"]["evidence"] is None
    assert props["Al2O3"]["evidence"] is None
    assert [h["code"] for h in body["hazards"]] == ["H373"]

    with SessionLocal() as db:
        row = db.execute(select(Listing)).scalar_one()
        assert row.document_id == doc_id and row.status == "published" and row.source == "pdf"

    mine = client.get("/api/listings/mine").json()
    assert [m["id"] for m in mine] == [body["id"]]
    assert mine[0]["filename"] == "report.pdf"


def test_changed_value_loses_its_evidence(client: TestClient, mock_llm) -> None:  # noqa: F811
    doc_id = _supplier_doc(client, mock_llm)
    body = client.post("/api/listings", json={
        "document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 320, "price_per_t": 1200,
        "properties": [{"param": "SiO2", "value": 60, "unit": "%"}]}).json()
    assert body["properties"][0]["evidence"] is None


def test_publishing_the_same_document_twice_is_409(client: TestClient, mock_llm) -> None:  # noqa: F811
    doc_id = _supplier_doc(client, mock_llm)
    payload = {"document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 320, "price_per_t": 1200}
    assert client.post("/api/listings", json=payload).status_code == 201
    r = client.post("/api/listings", json=payload)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "already_published"


def test_unknown_material_and_bad_quantity_are_rejected(client: TestClient, mock_llm) -> None:  # noqa: F811
    doc_id = _supplier_doc(client, mock_llm)
    r = client.post("/api/listings", json={
        "document_id": doc_id, "material_id": "unknown", "quantity_tpm": 320, "price_per_t": 1200})
    assert r.status_code == 422
    assert r.json()["error"]["message"] == "Please choose the material from the list."
    r = client.post("/api/listings", json={
        "document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 0, "price_per_t": 1200})
    assert r.status_code == 422


def test_cannot_publish_someone_elses_document(client: TestClient, mock_llm) -> None:  # noqa: F811
    doc_id = _supplier_doc(client, mock_llm)
    with TestClient(client.app) as other:
        _signup(other, "other-seller", "supplier")
        r = other.post("/api/listings", json={
            "document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 1, "price_per_t": 1})
        assert r.status_code == 404


def test_buyer_cannot_publish_listing_and_supplier_cannot_publish_requirement(client: TestClient) -> None:
    _signup(client, "a-buyer", "buyer")
    assert client.post("/api/listings", json={
        "document_id": 1, "material_id": "MAT-ASH-01", "quantity_tpm": 1, "price_per_t": 1}).status_code == 403
    with TestClient(client.app) as other:
        _signup(other, "a-seller", "supplier")
        assert other.post("/api/requirements", json={
            "document_id": 1, "material_id": "MAT-ASH-01", "quantity_tpm": 1,
            "max_delivered_price_per_t": 1, "duration_months": 12}).status_code == 403


def test_publish_requirement_with_thresholds(client: TestClient, mock_llm) -> None:  # noqa: F811
    _signup(client, "ash-buyer", "buyer")
    mock_llm(BUYER_LLM_ANSWER)
    doc_id = _upload(client, make_pdf([BUYER_LINES]), kind="buyer_requirement").json()["document_id"]
    r = client.post("/api/requirements", json={
        "document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 500,
        "max_delivered_price_per_t": 1350, "duration_months": 12,
        "thresholds": [
            {"param": "LOI", "op": "<=", "value": 5, "unit": "%"},       # unchanged → evidence kept
            {"param": "Moisture", "op": "<=", "value": 1, "unit": "%"},  # added by the user
        ]})
    assert r.status_code == 201, r.text
    t = {x["param"]: x for x in r.json()["thresholds"]}
    assert t["LOI"]["evidence"] == "LOI: max 5 %" and t["LOI"]["op"] == "<="
    assert t["Moisture"]["evidence"] is None
    with SessionLocal() as db:
        row = db.execute(select(Requirement)).scalar_one()
        assert row.duration_months == 12 and row.status == "published"


def test_requirement_threshold_with_changed_operator_loses_evidence(client: TestClient, mock_llm) -> None:  # noqa: F811
    _signup(client, "ash-buyer", "buyer")
    mock_llm(BUYER_LLM_ANSWER)
    doc_id = _upload(client, make_pdf([BUYER_LINES]), kind="buyer_requirement").json()["document_id"]
    body = client.post("/api/requirements", json={
        "document_id": doc_id, "material_id": "MAT-ASH-01", "quantity_tpm": 500,
        "max_delivered_price_per_t": 1350, "duration_months": 12,
        "thresholds": [{"param": "LOI", "op": ">=", "value": 5, "unit": "%"}]}).json()
    assert body["thresholds"][0]["evidence"] is None


def test_scanned_pdf_can_be_published_from_manual_entry(client: TestClient) -> None:
    _signup(client, "scan-seller", "supplier")
    doc_id = _upload(client, scanned_pdf()).json()["document_id"]
    r = client.post("/api/listings", json={
        "document_id": doc_id, "material_id": "MAT-MET-01", "quantity_tpm": 40, "price_per_t": 28000})
    assert r.status_code == 201, r.text
    assert r.json()["properties"] == [] and r.json()["hazards"] == []
