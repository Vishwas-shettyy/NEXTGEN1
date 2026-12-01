"""SQLAlchemy models: a 1:1 mirror of CODE.md §3."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

_EMPTY_JSON_LIST = text("'[]'::jsonb")


def _created_at() -> Mapped[datetime | None]:
    # Nullable with DEFAULT now(), exactly as CODE.md §3. Note: in SQLAlchemy 2, Mapped[X] without "| None"
    # (including Mapped[Any]) means NOT NULL, so JSONB columns below set nullable=True explicitly.
    return mapped_column(DateTime(timezone=True), nullable=True, server_default=func.now())


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (Index("companies_loc_gix", "location", postgresql_using="gist"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_code: Mapped[str | None] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    sector: Mapped[str | None] = mapped_column(Text)
    industrial_belt: Mapped[str | None] = mapped_column(Text)
    # spatial_index=False: the GIST index is declared above with the name from CODE.md §3
    location: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False), nullable=False
    )
    contact_person: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = _created_at()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('supplier','buyer','both')", name="users_role_check"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    accepted_terms_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = _created_at()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("kind IN ('supplier_sds','buyer_requirement')", name="documents_kind_check"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(Text)
    storage_path: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    text_extracted: Mapped[bool | None] = mapped_column(Boolean)
    raw_text: Mapped[Any] = mapped_column(JSONB, nullable=True)
    extraction: Mapped[Any] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime | None] = _created_at()


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint("source IN ('pdf','team_input')", name="listings_source_check"),
        CheckConstraint("status IN ('draft','published','paused')", name="listings_status_check"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    material_id: Mapped[str] = mapped_column(Text, nullable=False)
    material_name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity_tpm: Mapped[Decimal | None] = mapped_column(Numeric)
    price_per_t: Mapped[Decimal | None] = mapped_column(Numeric)  # may be negative (gate fee)
    properties: Mapped[Any] = mapped_column(JSONB, nullable=True, server_default=_EMPTY_JSON_LIST)
    hazards: Mapped[Any] = mapped_column(JSONB, nullable=True, server_default=_EMPTY_JSON_LIST)
    tier: Mapped[str | None] = mapped_column(Text, server_default="TIER_1_DIRECT")
    source: Mapped[str | None] = mapped_column(Text, server_default="pdf")
    status: Mapped[str | None] = mapped_column(Text, server_default="draft")
    created_at: Mapped[datetime | None] = _created_at()


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (
        CheckConstraint("source IN ('pdf','team_input')", name="requirements_source_check"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    material_id: Mapped[str] = mapped_column(Text, nullable=False)
    material_name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity_tpm: Mapped[Decimal | None] = mapped_column(Numeric)
    max_delivered_price_per_t: Mapped[Decimal | None] = mapped_column(Numeric)
    duration_months: Mapped[int | None] = mapped_column(Integer, server_default="12")
    thresholds: Mapped[Any] = mapped_column(JSONB, nullable=True, server_default=_EMPTY_JSON_LIST)
    source: Mapped[str | None] = mapped_column(Text, server_default="pdf")
    status: Mapped[str | None] = mapped_column(Text, server_default="draft")
    created_at: Mapped[datetime | None] = _created_at()


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("listing_id", "requirement_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id"))
    requirement_id: Mapped[int | None] = mapped_column(ForeignKey("requirements.id"))
    road_km: Mapped[Decimal | None] = mapped_column(Numeric)
    duration_min: Mapped[Decimal | None] = mapped_column(Numeric)
    distance_method: Mapped[str | None] = mapped_column(Text)
    freight_rate: Mapped[Decimal | None] = mapped_column(Numeric)
    delivered_per_t: Mapped[Decimal | None] = mapped_column(Numeric)
    headroom_per_t: Mapped[Decimal | None] = mapped_column(Numeric)
    spec_fit: Mapped[Any] = mapped_column(JSONB, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer)
    reasons: Mapped[Any] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime | None] = _created_at()


class InterestRequest(Base):
    __tablename__ = "interest_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','accepted','declined')", name="interest_requests_status_check"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id"))
    buyer_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text, server_default="pending")
    created_at: Mapped[datetime | None] = _created_at()


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open','deal_confirmed','closed')", name="conversations_status_check"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("interest_requests.id"), unique=True)
    supplier_company_id: Mapped[int | None] = mapped_column(Integer)
    buyer_company_id: Mapped[int | None] = mapped_column(Integer)
    listing_id: Mapped[int | None] = mapped_column(Integer)
    requirement_id: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(Text, server_default="open")
    created_at: Mapped[datetime | None] = _created_at()


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("kind IN ('text','offer','system')", name="messages_kind_check"),
        CheckConstraint(
            "offer_status IN ('open','accepted','declined','countered')",
            name="messages_offer_status_check",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"))
    sender_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str | None] = mapped_column(Text, server_default="text")
    body: Mapped[str | None] = mapped_column(Text)
    offer: Mapped[Any] = mapped_column(JSONB, nullable=True)
    offer_status: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = _created_at()


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id"), unique=True)
    offer_message_id: Mapped[int | None] = mapped_column(Integer)
    price_per_t: Mapped[Decimal | None] = mapped_column(Numeric)
    quantity_tpm: Mapped[Decimal | None] = mapped_column(Numeric)
    duration_months: Mapped[int | None] = mapped_column(Integer)
    deal_value: Mapped[Decimal | None] = mapped_column(Numeric)
    fee_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    fee_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    fee_payer: Mapped[str | None] = mapped_column(Text, server_default="buyer")
    created_at: Mapped[datetime | None] = _created_at()


class AiLog(Base):
    __tablename__ = "ai_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(Text)
    prompt: Mapped[str | None] = mapped_column(Text)
    response: Mapped[str | None] = mapped_column(Text)
    valid: Mapped[bool | None] = mapped_column(Boolean)
    dropped_fields: Mapped[Any] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime | None] = _created_at()
