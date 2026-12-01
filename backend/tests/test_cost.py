"""services/cost.py (CODE.md §6.2–6.3)."""

from app.services.cost import delivered_per_t, freight_per_t, headroom_per_t


def test_delivered_is_price_plus_km_times_rate() -> None:
    assert delivered_per_t(400, 22, 4) == 488  # 22 km × 4 + 400


def test_unknown_price_gives_unknown_delivered_and_headroom() -> None:
    assert delivered_per_t(None, 22, 4) is None
    assert headroom_per_t(1350, None) is None
    assert headroom_per_t(None, 488) is None


def test_negative_price_gate_fee_is_handled() -> None:
    assert delivered_per_t(-150, 22, 4) == -62
    assert headroom_per_t(100, -62) == 162


def test_headroom_negative_when_over_budget_and_freight_rounds() -> None:
    assert headroom_per_t(450, 488) == -38
    assert freight_per_t(12.34, 4) == 49.36
