"""Tests run against a separate database `symbio_test` on the same PostGIS server."""

import os
import tempfile
from collections.abc import Iterator

import psycopg
import pytest

_ADMIN_DSN = os.environ.get("TEST_ADMIN_DSN", "postgresql://symbio:symbio@localhost:5432/symbio")
_TEST_DB = "symbio_test"
os.environ["DATABASE_URL"] = f"postgresql+psycopg://symbio:symbio@localhost:5432/{_TEST_DB}"
os.environ["SEED_PASSWORD"] = "seed-pass-123"
os.environ["JWT_SECRET"] = "test-secret-at-least-32-bytes-long!!"
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="symbio-test-uploads-")
# Tests never call a real LLM: no key by default; tests that need one set it and mock the HTTP transport.
os.environ["LLM_PROVIDER"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_MODEL"] = ""
# Tests never call the real OSRM: empty URL = approximate distance; routing tests mock the HTTP transport.
os.environ["OSRM_URL"] = ""

with psycopg.connect(_ADMIN_DSN, autocommit=True) as _conn:
    if not _conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (_TEST_DB,)).fetchone():
        _conn.execute(f'CREATE DATABASE "{_TEST_DB}"')

from fastapi.testclient import TestClient

from app.db import Base, engine, init_db
from app.main import app


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    init_db()
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
