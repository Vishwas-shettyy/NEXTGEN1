"""verify.py: the anti-hallucination gate (CODE.md §5.3 + §11)."""

from app.services.pdf_text import extract_text
from app.services.verify import norm, number_in_evidence, numbers_in, verify_extraction
from tests.helpers import make_pdf, supplier_pdf

ALLOWED = {"MAT-ASH-01", "MAT-BIO-01"}


def _pdf():
    return extract_text(supplier_pdf())


def _supplier(**overrides):
    data = {
        "material_id": "MAT-ASH-01",
        "material_name": {"value": "Boiler fly ash", "evidence": "Product: Boiler fly ash (Class F)", "page": 1},
        "quantity_tpm": {"value": 320, "evidence": "Available quantity: 320 tonnes per month", "page": 1},
        "price_per_t": {"value": 1200, "evidence": "Ex-works price: Rs 1,200 per tonne", "page": 1},
        "properties": [{"param": "SiO2", "value": 58, "unit": "%", "evidence": "SiO2: 58.0 %", "page": 1}],
        "hazards": [],
    }
    data.update(overrides)
    return data


# ---- the four cases from CODE.md §11 ----
def test_valid_fields_are_kept_with_verified_true() -> None:
    out = verify_extraction(_supplier(), _pdf(), "supplier_sds", ALLOWED)
    f = out["fields"]
    assert f["material_id"] == "MAT-ASH-01"
    assert f["quantity_tpm"] == {"value": 320.0, "evidence": "Available quantity: 320 tonnes per month",
                                 "page": 1, "verified": True}
    assert f["price_per_t"]["value"] == 1200.0  # "1,200" in the quote
    assert f["properties"][0]["value"] == 58.0  # "58.0" in the quote
    assert out["dropped_fields"] == []
    assert out["coverage"] == 1.0


def test_fabricated_quote_is_dropped() -> None:
    data = _supplier(price_per_t={"value": 900, "evidence": "Price: Rs 900 per tonne delivered", "page": 1})
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert out["fields"]["price_per_t"] == {"value": None, "evidence": None, "page": None, "verified": False}
    assert out["dropped_fields"] == [{"field": "price_per_t", "reason": "evidence_not_found"}]


def test_number_not_in_quote_is_dropped() -> None:
    # Real quote, but the number was changed by the "LLM".
    data = _supplier(quantity_tpm={"value": 500, "evidence": "Available quantity: 320 tonnes per month", "page": 1})
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert out["fields"]["quantity_tpm"]["value"] is None
    assert out["dropped_fields"] == [{"field": "quantity_tpm", "reason": "number_not_in_evidence"}]


def test_bad_material_id_becomes_unknown() -> None:
    out = verify_extraction(_supplier(material_id="MAT-GOLD-99"), _pdf(), "supplier_sds", ALLOWED)
    assert out["fields"]["material_id"] == "unknown"


# ---- edge cases ----
def test_dropped_fields_never_contain_the_unverified_value() -> None:
    data = _supplier(price_per_t={"value": 777, "evidence": "invented 777", "page": 1})
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert "777" not in str(out)


def test_missing_evidence_is_dropped() -> None:
    data = _supplier(price_per_t={"value": 1200, "evidence": "  ", "page": 1})
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert out["dropped_fields"] == [{"field": "price_per_t", "reason": "missing_evidence"}]


def test_null_value_is_missing_not_dropped() -> None:
    data = _supplier(price_per_t={"value": None, "evidence": None, "page": None})
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert out["fields"]["price_per_t"]["value"] is None
    assert out["dropped_fields"] == []
    assert out["coverage"] == 1.0  # 4 of 4 values that were proposed passed


def test_wrong_page_falls_back_to_whole_document_and_records_real_page() -> None:
    data = _supplier(properties=[{"param": "Moisture", "value": 0.8, "unit": "%",
                                  "evidence": "Moisture content: 0.8 %", "page": 1}])  # it is on page 2
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert out["fields"]["properties"][0]["page"] == 2


def test_string_number_value_is_rejected_as_invalid_format() -> None:
    data = _supplier(quantity_tpm={"value": "320", "evidence": "Available quantity: 320 tonnes per month", "page": 1})
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert out["dropped_fields"] == [{"field": "quantity_tpm", "reason": "invalid_format"}]


def test_hazard_needs_real_evidence() -> None:
    data = _supplier(hazards=[
        {"code": "H373", "text": "May cause damage to organs", "page": 2,
         "evidence": "Hazard statement: H373 May cause damage to organs through prolonged exposure"},
        {"code": "H350", "text": "May cause cancer", "evidence": "H350 May cause cancer", "page": 2},
    ])
    out = verify_extraction(data, _pdf(), "supplier_sds", ALLOWED)
    assert [h["code"] for h in out["fields"]["hazards"]] == ["H373"]
    assert out["dropped_fields"] == [{"field": "hazards[1]", "reason": "evidence_not_found"}]


def test_buyer_threshold_op_must_be_valid() -> None:
    pdf = extract_text(make_pdf(
        [["TEST FIXTURE buyer spec", "LOI must be below 5 %", "Requirement: 500 tonnes per month for 12 months"]]))
    data = {
        "material_id": "MAT-ASH-01",
        "material_name": {"value": None},
        "quantity_tpm": {"value": 500, "evidence": "Requirement: 500 tonnes per month", "page": 1},
        "max_delivered_price_per_t": {"value": None},
        "duration_months": {"value": 12, "evidence": "for 12 months", "page": 1},
        "thresholds": [
            {"param": "LOI", "op": "<=", "value": 5, "unit": "%", "evidence": "LOI must be below 5 %", "page": 1},
            {"param": "LOI", "op": "<", "value": 5, "unit": "%", "evidence": "LOI must be below 5 %", "page": 1},
        ],
    }
    out = verify_extraction(data, pdf, "buyer_requirement", ALLOWED)
    assert out["fields"]["duration_months"]["value"] == 12
    assert len(out["fields"]["thresholds"]) == 1
    assert out["dropped_fields"] == [{"field": "thresholds[1]", "reason": "invalid_format"}]


def test_norm_unifies_subscripts_dashes_stars_and_spaces() -> None:
    assert norm("  SiO₂*  –  58 %\n") == "sio2 - 58 %"
    assert norm("Al₂O₃") == "al2o3"


def test_number_formats() -> None:
    assert number_in_evidence(58, "SiO2: 58.0 %")
    assert number_in_evidence(58000, "58,000 t")
    assert number_in_evidence(120000, "₹1,20,000 per month")
    assert number_in_evidence(5.8, "LOI 5.8%")
    assert not number_in_evidence(2, "SiO2 58 %")  # digit glued to a formula is not a value
    assert not number_in_evidence(350, "H350")


def test_signs_and_ranges() -> None:
    assert numbers_in("gate fee -150 per t") == [-150]
    assert numbers_in("SiO2 55-60 %") == [55, 60]  # a range, not -60
    assert not number_in_evidence(-150, "price 150 per t")  # a sign flip is not in the quote
    assert number_in_evidence(150, "price 150 per t")
