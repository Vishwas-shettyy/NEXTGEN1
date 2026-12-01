"""The created tables must match CODE.md §3 (regression: Mapped[...] without None silently adds NOT NULL)."""

from sqlalchemy import text

from app.db import engine

# Every NOT NULL column in CODE.md §3, besides the SERIAL primary keys.
SPEC_NOT_NULL = {
    "companies.name", "companies.location",
    "users.company_id", "users.username", "users.password_hash", "users.role",
    "listings.material_id", "listings.material_name",
    "requirements.material_id", "requirements.material_name",
}
TABLES = ("companies", "users", "documents", "listings", "requirements", "matches", "interest_requests",
          "conversations", "messages", "deals", "ai_logs")


def test_not_null_columns_match_spec() -> None:
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT table_name || '.' || column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND is_nullable = 'NO' AND column_name <> 'id' "
            "AND table_name = ANY(:tables)"), {"tables": list(TABLES)}).scalars().all()
    assert set(rows) == SPEC_NOT_NULL


def test_gist_index_exists() -> None:
    with engine.connect() as conn:
        indexdef = conn.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'companies_loc_gix'")).scalar_one()
    assert "USING gist (location)" in indexdef
