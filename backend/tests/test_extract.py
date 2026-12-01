"""pdf_text, extract (prompts + truncation) and llm_client (Gemini over mocked HTTP)."""

import pytest

from app.config import get_settings
from app.db import SessionLocal
from app.models import AiLog
from app.services import llm_client
from app.services.extract import SupplierExtraction, document_text, system_prompt, user_prompt
from app.services.llm_client import complete_json
from app.services.pdf_text import PdfError, PdfText, extract_text
from tests.helpers import FakeGemini, make_pdf, scanned_pdf, supplier_pdf


@pytest.fixture
def gemini_key(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "gemini")
    monkeypatch.setattr(s, "llm_api_key", "test-key")
    monkeypatch.setattr(s, "llm_model", "")


VALID = {
    "material_id": "MAT-ASH-01",
    "material_name": {"value": "Boiler fly ash", "evidence": "Product: Boiler fly ash (Class F)", "page": 1},
    "quantity_tpm": {"value": 320, "evidence": "Available quantity: 320 tonnes per month", "page": 1},
    "price_per_t": {"value": None, "evidence": None, "page": None},
    "properties": [],
    "hazards": [],
}


# ---------- pdf_text ----------
def test_text_pdf_gives_lines_per_page() -> None:
    pdf = extract_text(supplier_pdf())
    assert pdf.text_extracted is True
    assert pdf.page_count == 2
    assert pdf.pages[0]["lines"][1] == "Product: Boiler fly ash (Class F)"
    assert pdf.pages[1]["page"] == 2


def test_scanned_pdf_has_text_extracted_false() -> None:
    pdf = extract_text(scanned_pdf())
    assert pdf.text_extracted is False
    assert pdf.page_count == 1


def test_short_text_below_50_chars_counts_as_scanned() -> None:
    assert extract_text(make_pdf([["Page 1 of 1"]])).text_extracted is False


def test_not_a_pdf_raises() -> None:
    with pytest.raises(PdfError):
        extract_text(b"%PDF-1.7 this is not really a pdf")


# ---------- prompts + truncation ----------
def test_system_prompt_injects_all_allowed_materials() -> None:
    prompt = system_prompt("supplier_sds")
    for mid in ("MAT-ASH-01", "MAT-HAZ-02", "MAT-PCB-01"):
        assert mid in prompt
    assert "pulverised fuel ash" in prompt
    assert "Never estimate, convert or invent values." in prompt
    assert '"price_per_t"' in prompt
    assert '"thresholds"' in system_prompt("buyer_requirement")


def test_user_prompt_is_page_tagged() -> None:
    text = user_prompt(extract_text(supplier_pdf()))
    assert "[p1] Product: Boiler fly ash (Class F)" in text
    assert "[p2] Moisture content: 0.8 %" in text


def test_long_document_keeps_keyword_lines_first_in_reading_order() -> None:
    filler = [f"General paragraph {i} about company history and certifications" for i in range(400)]
    pages = [{"page": 1, "lines": filler[:200] + ["LOI: 4.2 %"] + filler[200:]},
             {"page": 2, "lines": ["Quantity available 320 tonnes"] + filler[:50]}]
    text = document_text(PdfText(page_count=2, pages=pages, text_extracted=True), max_chars=2000)
    assert len(text) <= 2000
    assert "[p1] LOI: 4.2 %" in text
    assert "[p2] Quantity available 320 tonnes" in text
    assert text.index("[p1] LOI") < text.index("[p2] Quantity")  # reading order kept


# ---------- llm_client ----------
def test_no_api_key_returns_none_and_makes_no_call() -> None:
    fake = FakeGemini(VALID)
    with SessionLocal() as db:
        assert complete_json("s", "u", SupplierExtraction, db=db, client_factory=fake.factory()) is None
    assert fake.requests == []


def test_gemini_request_shape_temperature_zero_and_key_header(gemini_key: None) -> None:
    fake = FakeGemini(VALID)
    with SessionLocal() as db:
        result = complete_json("SYS", "USER", SupplierExtraction, db=db, client_factory=fake.factory())
        assert result is not None and result.valid and result.data == VALID
        logs = db.query(AiLog).all()
    req = fake.requests[0]
    assert str(req.url).endswith("/v1beta/models/gemini-3.5-flash-lite:generateContent")
    assert req.headers["x-goog-api-key"] == "test-key"
    assert "key=" not in str(req.url)
    body = fake.body()
    assert body["generationConfig"] == {"temperature": 0, "responseMimeType": "application/json"}
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert body["contents"][0]["parts"][0]["text"] == "USER"
    assert len(logs) == 1 and logs[0].valid is True and "test-key" not in (logs[0].prompt + logs[0].response)


def test_invalid_json_is_retried_once(gemini_key: None) -> None:
    fake = FakeGemini("not json {", VALID)
    with SessionLocal() as db:
        result = complete_json("s", "u", SupplierExtraction, db=db, client_factory=fake.factory())
        assert [row.valid for row in db.query(AiLog).order_by(AiLog.id)] == [False, True]
    assert len(fake.requests) == 2
    assert result is not None and result.valid


def test_invalid_twice_returns_last_parseable_answer_marked_invalid(gemini_key: None) -> None:
    partial = {"material_id": "MAT-ASH-01", "quantity_tpm": {"value": 320}}  # missing required keys
    fake = FakeGemini("garbage", partial)
    with SessionLocal() as db:
        result = complete_json("s", "u", SupplierExtraction, db=db, client_factory=fake.factory())
    assert result is not None and result.valid is False and result.data == partial
    assert len(fake.requests) == 2  # no third try


def test_api_error_returns_none_and_is_logged(gemini_key: None) -> None:
    fake = FakeGemini(status=500)
    with SessionLocal() as db:
        assert complete_json("s", "u", SupplierExtraction, db=db, client_factory=fake.factory()) is None
        row = db.query(AiLog).one()
    assert row.valid is False and row.response.startswith("ERROR HTTP 500")


def test_blocked_prompt_returns_none(gemini_key: None, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})

    with SessionLocal() as db:
        out = complete_json("s", "u", SupplierExtraction, db=db,
                            client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
        assert out is None
        assert "SAFETY" in db.query(AiLog).one().response


def test_unsupported_provider_is_treated_as_no_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "llm_provider", "something-else")
    monkeypatch.setattr(s, "llm_api_key", "k")
    assert llm_client.llm_available() is False
