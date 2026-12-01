"""Estimated delivered cost (CODE.md §6.2–6.3). Deterministic; every number shown says "Estimated"."""


def freight_per_t(km: float, rate_per_t_km: float) -> float:
    return round(km * rate_per_t_km, 2)


def delivered_per_t(price_per_t: float | None, km: float, rate_per_t_km: float) -> float | None:
    """price + km × rate. A negative price (gate fee) is allowed. Unknown price → unknown delivered."""
    if price_per_t is None:
        return None
    return round(price_per_t + freight_per_t(km, rate_per_t_km), 2)


def headroom_per_t(max_delivered_per_t: float | None, delivered: float | None) -> float | None:
    """How far below the buyer's max the delivered cost is (negative = over budget)."""
    if max_delivered_per_t is None or delivered is None:
        return None
    return round(max_delivered_per_t - delivered, 2)
