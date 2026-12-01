"""POST /uploads and GET /documents/{id}/file, with the LLM mocked."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import SessionLocal
from app.models import AiLog, Document
from app.services import llm_client
from app.services.verify import norm
from tests.helpers import FakeGemini, scanned_pdf, supplier_pdf

SAFETY_WORDS = ("safe", "compatible", "approved", "certified")


def _signup(client: TestClient, username: str, role: str) -> None:
    r = client.post("/api/auth/signup", json={
        "username": username, "password": "pass-12345", "accepted_terms": True,
        "company_name": f"{username} Ltd", "role": role, "lat": 11.0, "lon": 77.0})
    assert r.status_code == 201, r.text


def _upload(client: TestClient, data: bytes, kind: str = "supplier_sds", name: str = "report.pdf",
            content_type: str = "application/pdf"):
    return client.post("/api/uploads", files={"file": (name, data, content_type)}, data={"kind": kind})


@pytest.fixture
def mock_llm(monkeypatch: pytest.MonkeyPatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "llm_api_key", "test-key")

    def install(*answers):
        fake = FakeGemini(*answers)
        monkeypatch.setattr(llm_client, "_http_client", fake.factory())
        return fake

    return install


# The "LLM" mixes real, fabricated and altered values. Only real ones may come back.
LLM_ANSWER = {
    "material_id": "MAT-ASH-01",
    "material_name": {"value": "Boiler fly ash", "evidence": "Product: Boiler fly ash (Class F)", "page": 1},
    "quantity_tpm": {"value": 320, "evidence": "Available quantity: 320 tonnes per month", "page": 1},
    "price_per_t": {"value": 950, "evidence": "Ex-works price: Rs 1,200 per tonne", "page": 1},  # altered number
    "properties": [
        {"param": "SiO2", "value": 58, "unit": "%", "evidence": "SiO2: 58.0 %", "page": 1},
        {"param": "Al2O3", "value": 27, "unit": "%", "evidence": "Al2O3: 27 %", "page": 1},  # fabricated quote
    ],
    "hazards": [{"code": "H373", "text": "May cause damage to organs", "page": 2,
                 "evidence": "Hazard statement: H373 May cause damage to organs through prolonged exposure"}],
}


def test_upload_returns_only_verified_values(client: TestClient, mock_llm) -> None:
    mock_llm(LLM_ANSWER)
    _signup(client, "ash-supplier", "supplier")
    r = _upload(client, supplier_pdf())
    assert r.status_code == 201, r.text
    body = r.json()
    f = body["extraction"]["fields"]
    assert body["text_extracted"] is True and body["page_count"] == 2
    assert f["material_id"] == "MAT-ASH-01"
    assert f["quantity_tpm"]["value"] == 320 and f["quantity_tpm"]["verified"] is True
    assert f["price_per_t"]["value"] is None  # 950 not in its quote → dropped
    assert [p["param"] for p in f["properties"]] == ["SiO2"]  # fabricated Al2O3 dropped
    assert f["hazards"][0]["code"] == "H373"
    assert body["extraction"]["dropped_fields"] == [
        {"field": "price_per_t", "reason": "number_not_in_evidence"},
        {"field": "properties[1]", "reason": "evidence_not_found"},
    ]
    assert body["extraction"]["coverage"] == pytest.approx(4 / 6, abs=0.001)
    assert "950" not in r.text and "Al2O3" not in r.text  # no unverified LLM value leaks out
    assert body["message"].startswith("Please check the values below")

    # Every returned value's evidence really is in the stored PDF text.
    with SessionLocal() as db:
        doc = db.get(Document, body["document_id"])
        full = norm("\n".join("\n".join(p["lines"]) for p in doc.raw_text))
        assert norm(f["quantity_tpm"]["evidence"]) in full
        assert doc.extraction == body["extraction"]
        log = db.query(AiLog).filter_by(document_id=doc.id).one()
        assert log.valid is True
        assert log.dropped_fields == body["extraction"]["dropped_fields"]
        assert Path(doc.storage_path).read_bytes()[:5] == b"%PDF-"


def test_scanned_pdf_returns_empty_fields_and_manual_message(client: TestClient, mock_llm) -> None:
    fake = mock_llm()
    _signup(client, "scan-supplier", "supplier")
    r = _upload(client, scanned_pdf())
    assert r.status_code == 201
    body = r.json()
    assert body["text_extracted"] is False
    assert "looks scanned" in body["message"]
    assert body["extraction"]["fields"]["material_id"] == "unknown"
    assert body["extraction"]["fields"]["quantity_tpm"]["value"] is None
    assert fake.requests == []  # no LLM call for a scanned PDF


def test_no_llm_key_returns_empty_fields_for_manual_entry(client: TestClient) -> None:
    _signup(client, "nokey-supplier", "supplier")
    body = _upload(client, supplier_pdf()).json()
    assert body["text_extracted"] is True
    assert body["message"] == "We couldn't read the values automatically this time. Please enter them manually."
    assert body["extraction"]["fields"]["price_per_t"]["value"] is None


def test_buyer_upload_uses_buyer_schema(client: TestClient, mock_llm) -> None:
    mock_llm({"material_id": "MAT-ASH-01", "material_name": {"value": None},
              "quantity_tpm": {"value": 320, "evidence": "Available quantity: 320 tonnes per month", "page": 1},
              "max_delivered_price_per_t": {"value": None}, "duration_months": {"value": None},
              "thresholds": [{"param": "LOI", "op": "<=", "value": 4.2, "unit": "%", "evidence": "LOI: 4.2 %",
                              "page": 1}]})
    _signup(client, "ash-buyer", "buyer")
    body = _upload(client, supplier_pdf(), kind="buyer_requirement").json()
    f = body["extraction"]["fields"]
    assert f["thresholds"][0]["op"] == "<=" and f["thresholds"][0]["value"] == 4.2
    assert "price_per_t" not in f and "properties" not in f  # supplier-only keys are not returned
    assert f["max_delivered_price_per_t"]["value"] is None  # explicit "not in document"


def test_wrong_role_is_403(client: TestClient) -> None:
    _signup(client, "only-buyer", "buyer")
    assert _upload(client, supplier_pdf(), kind="supplier_sds").status_code == 403


def test_not_logged_in_is_401(client: TestClient) -> None:
    assert _upload(client, supplier_pdf()).status_code == 401


def test_non_pdf_is_rejected(client: TestClient) -> None:
    _signup(client, "txt-supplier", "supplier")
    r = _upload(client, b"hello world", name="notes.txt", content_type="text/plain")
    assert r.status_code == 415
    r = _upload(client, b"not a pdf at all", name="fake.pdf")  # right name, wrong bytes
    assert r.status_code == 415


def test_file_over_15_mb_is_413(client: TestClient) -> None:
    _signup(client, "big-supplier", "supplier")
    r = _upload(client, b"%PDF-1.7\n" + b"0" * (15 * 1024 * 1024 + 1))
    assert r.status_code == 413
    assert "15 MB" in r.json()["error"]["message"]


def test_document_file_streams_to_owner_only(client: TestClient, mock_llm) -> None:
    mock_llm(LLM_ANSWER)
    _signup(client, "owner-supplier", "supplier")
    doc_id = _upload(client, supplier_pdf()).json()["document_id"]
    r = client.get(f"/api/documents/{doc_id}/file")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
    assert r.content[:5] == b"%PDF-"

    from app.main import app
    with TestClient(app) as other:
        _signup(other, "someone-else", "buyer")
        assert other.get(f"/api/documents/{doc_id}/file").status_code == 404
    client.post("/api/auth/logout")
    assert client.get(f"/api/documents/{doc_id}/file").status_code == 401


def test_no_safety_words_in_user_facing_text(client: TestClient, mock_llm) -> None:
    mock_llm(LLM_ANSWER)
    _signup(client, "words-supplier", "supplier")
    body = _upload(client, supplier_pdf()).json()
    from app.routers import uploads
    for text in (body["message"], uploads.MSG_SCANNED, uploads.MSG_NO_AI, uploads.MSG_PARTIAL):
        assert not any(w in text.lower() for w in SAFETY_WORDS), text
