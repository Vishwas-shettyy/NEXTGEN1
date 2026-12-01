import pytest
from fastapi.testclient import TestClient

from app.data.seed import seed
from app.db import SessionLocal
from app.deps import require_role
from app.errors import ApiError
from app.main import app
from app.models import User

# Test fixture data only (not the team's facilities.json).
FIXTURE_FACILITIES = [
    {"id": "FAC-90", "name": "Test Paper Mill", "sector": "Paper", "industrial_belt": "Test Belt",
     "lat": 11.10, "lon": 77.30, "role": "supplier"},
    {"id": "FAC-91", "name": "Test Cement Works", "sector": "Cement", "industrial_belt": "Test Belt",
     "lat": 11.20, "lon": 77.40, "role": "buyer"},
]

NEW_COMPANY = {
    "username": "acme-buyer",
    "password": "s3cret-pass",
    "accepted_terms": True,
    "company_name": "Acme Bricks",
    "role": "buyer",
    "lat": 12.97,
    "lon": 77.59,
    "industrial_belt": "Bengaluru North",
    "contact_person": "R. Kumar",
    "phone": "+91 98450 00000",
}


def _seed() -> None:
    with SessionLocal() as db:
        seed(db, FIXTURE_FACILITIES, "seed-pass-123", with_team_listings=False)


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_me_without_token_is_401(client: TestClient) -> None:
    r = client.get("/api/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "not_authenticated"


def test_me_with_garbage_token_is_401(client: TestClient) -> None:
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_login_wrong_password_is_401_with_friendly_message(client: TestClient) -> None:
    _seed()
    r = client.post("/api/auth/login", json={"username": "fac-90", "password": "wrong-password"})
    assert r.status_code == 401
    assert r.json() == {"error": {"code": "wrong_credentials", "message": "Wrong username or password"}}


def test_login_unknown_user_gives_same_message(client: TestClient) -> None:
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "whatever1"})
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Wrong username or password"


def test_signup_new_company_sets_httponly_cookie_and_me_works(client: TestClient) -> None:
    r = client.post("/api/auth/signup", json=NEW_COMPANY)
    assert r.status_code == 201, r.text
    assert "httponly" in r.headers["set-cookie"].lower()
    assert "access_token" not in r.json()  # token only lives in the cookie
    me = client.get("/api/auth/me").json()
    assert me["username"] == "acme-buyer"
    assert me["role"] == "buyer"
    assert me["company"]["name"] == "Acme Bricks"
    assert me["company"]["lat"] == pytest.approx(12.97)
    assert me["company"]["lon"] == pytest.approx(77.59)


def test_signup_requires_terms(client: TestClient) -> None:
    r = client.post("/api/auth/signup", json={**NEW_COMPANY, "accepted_terms": False})
    assert r.status_code == 422
    assert "accept the Terms" in r.json()["error"]["message"]


def test_signup_new_company_requires_location(client: TestClient) -> None:
    body = {k: v for k, v in NEW_COMPANY.items() if k not in ("lat", "lon")}
    r = client.post("/api/auth/signup", json=body)
    assert r.status_code == 422
    assert "location" in r.json()["error"]["message"]


def test_signup_duplicate_username_is_409(client: TestClient) -> None:
    assert client.post("/api/auth/signup", json=NEW_COMPANY).status_code == 201
    r = client.post("/api/auth/signup", json={**NEW_COMPANY, "company_name": "Other"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "username_taken"


def test_claim_seeded_facility(client: TestClient) -> None:
    _seed()
    claim = {"facility_code": "fac-90", "username": "paper-mill", "password": "new-pass-456", "accepted_terms": True}
    r = client.post("/api/auth/signup", json=claim)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["role"] == "supplier"  # role comes from the seeded facility
    assert body["company"]["facility_code"] == "FAC-90"
    assert body["company"]["lat"] == pytest.approx(11.10)

    # The seed password no longer works; the new one does.
    assert client.post("/api/auth/login", json={"username": "fac-90", "password": "seed-pass-123"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "paper-mill", "password": "new-pass-456"}).status_code == 200

    # A facility can only be claimed once.
    again = client.post("/api/auth/signup", json={**claim, "username": "someone-else"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "facility_already_claimed"


def test_claim_unknown_facility_is_404(client: TestClient) -> None:
    r = client.post("/api/auth/signup", json={
        "facility_code": "FAC-404", "username": "ghost", "password": "pass-12345", "accepted_terms": True})
    assert r.status_code == 404


def test_two_sessions_see_their_own_company(client: TestClient) -> None:
    """Simulates browser 1 (new sign-up) and browser 2 (seeded account) with separate cookie jars."""
    _seed()
    with TestClient(app) as browser1, TestClient(app) as browser2:
        assert browser1.post("/api/auth/signup", json=NEW_COMPANY).status_code == 201
        assert browser2.post("/api/auth/login", json={"username": "fac-91", "password": "seed-pass-123"}).status_code == 200
        assert browser1.get("/api/auth/me").json()["company"]["name"] == "Acme Bricks"
        assert browser2.get("/api/auth/me").json()["company"]["name"] == "Test Cement Works"


def test_session_is_200_with_null_user_when_logged_out(client: TestClient) -> None:
    r = client.get("/api/auth/session")
    assert r.status_code == 200
    assert r.json() == {"user": None}
    client.post("/api/auth/signup", json=NEW_COMPANY)
    assert client.get("/api/auth/session").json()["user"]["username"] == "acme-buyer"


def test_logout_clears_cookie(client: TestClient) -> None:
    client.post("/api/auth/signup", json=NEW_COMPANY)
    assert client.get("/api/auth/me").status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_belts_lists_seeded_industrial_belts(client: TestClient) -> None:
    _seed()
    belts = client.get("/api/auth/belts").json()
    assert belts == [{"name": "Test Belt", "lat": pytest.approx(11.15), "lon": pytest.approx(77.35), "companies": 2}]


def test_require_role() -> None:
    def user(role: str) -> User:
        return User(id=1, company_id=1, username="u", password_hash="x", role=role)

    supplier_only = require_role("supplier")
    assert supplier_only(user("supplier")).role == "supplier"
    assert supplier_only(user("both")).role == "both"
    with pytest.raises(ApiError) as exc:
        supplier_only(user("buyer"))
    assert exc.value.status_code == 403


def test_seed_is_idempotent() -> None:
    _seed()
    _seed()
    with SessionLocal() as db:
        assert db.query(User).count() == 2
