"""services/routing.py: OSRM mocked; failures fall back to straight line × 1.3 (RULES.md §5.6)."""

import httpx
import pytest

from app.config import get_settings
from app.services import routing

A = (11.0168, 76.9558)  # (lat, lon)
B = (11.1085, 77.3411)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch):
    routing.clear_cache()
    monkeypatch.setattr(get_settings(), "osrm_url", "https://osrm.test")
    yield
    routing.clear_cache()


def _mock(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    monkeypatch.setattr(routing, "_http_client", lambda: httpx.Client(transport=httpx.MockTransport(wrapped)))
    return seen


def test_osrm_ok_returns_road_km_and_minutes_and_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _mock(monkeypatch, lambda r: httpx.Response(
        200, json={"code": "Ok", "routes": [{"distance": 22340.0, "duration": 2100.0}]}))
    r = routing.road_route(A, B)
    assert (r.km, r.minutes, r.method) == (22.3, 35.0, "osrm")
    # lon,lat order, overview=false
    assert seen[0].url.path == "/route/v1/driving/76.9558,11.0168;77.3411,11.1085"
    assert seen[0].url.params["overview"] == "false"
    routing.road_route(A, B)
    assert len(seen) == 1  # second call served from the cache


def test_timeout_falls_back_to_approx(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    _mock(monkeypatch, boom)
    r = routing.road_route(A, B)
    assert r.method == "approx" and r.minutes is None
    assert r.km == round(routing.haversine_km(A, B) * 1.3, 1)


def test_no_route_and_http_error_fall_back(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"code": "NoRoute", "routes": []}))
    assert routing.road_route(A, B).method == "approx"
    routing.clear_cache()
    _mock(monkeypatch, lambda r: httpx.Response(503))
    assert routing.road_route(A, B).method == "approx"


def test_after_a_failure_osrm_is_skipped_for_a_while(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    seen = _mock(monkeypatch, boom)
    routing.road_route(A, B)
    routing.road_route(B, A)
    assert len(seen) == 1


def test_empty_osrm_url_uses_approx_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "osrm_url", "")
    seen = _mock(monkeypatch, lambda r: httpx.Response(500))
    assert routing.road_route(A, B).method == "approx"
    assert seen == []
