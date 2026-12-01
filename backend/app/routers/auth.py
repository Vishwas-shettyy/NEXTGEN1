"""Auth: signup (new company or claim a seeded facility), login, me, logout, belts."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import (
    COOKIE_NAME,
    create_token,
    get_current_user,
    get_optional_user,
    hash_password,
    verify_password,
)
from app.errors import ApiError
from app.models import Company, User
from app.schemas import BeltOut, CompanyOut, LoginIn, SessionOut, SignupIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _company_out(db: Session, company: Company) -> CompanyOut:
    geom = cast(Company.location, Geometry)
    lon, lat = db.execute(
        select(func.ST_X(geom), func.ST_Y(geom)).where(Company.id == company.id)
    ).one()
    return CompanyOut(
        id=company.id,
        facility_code=company.facility_code,
        name=company.name,
        sector=company.sector,
        industrial_belt=company.industrial_belt,
        lat=lat,
        lon=lon,
        contact_person=company.contact_person,
        phone=company.phone,
    )


def user_out(db: Session, user: User) -> UserOut:
    company = db.get(Company, user.company_id)
    assert company is not None  # users.company_id is NOT NULL + FK
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,  # type: ignore[arg-type]  # DB CHECK constraint guarantees the Literal
        company=_company_out(db, company),
    )


def _set_auth_cookie(response: Response, user_id: int) -> None:
    settings = get_settings()
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_token(user_id),
        max_age=settings.jwt_expire_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]  # validated values: lax|strict|none
        path="/",
    )


def _username_taken(db: Session, username: str, except_user_id: int | None = None) -> bool:
    stmt = select(User.id).where(User.username == username)
    if except_user_id is not None:
        stmt = stmt.where(User.id != except_user_id)
    return db.execute(stmt).first() is not None


@router.post("/signup", response_model=UserOut, status_code=201)
def signup(body: SignupIn, response: Response, db: Session = Depends(get_db)) -> UserOut:
    username = body.username.lower()
    now = datetime.now(UTC)

    if body.facility_code:
        # Claim a seeded facility: its seeded user gets the new username + password.
        code = body.facility_code.strip().upper()
        company = db.execute(select(Company).where(Company.facility_code == code)).scalar_one_or_none()
        if company is None:
            raise ApiError(404, "facility_not_found", "We couldn't find that facility code. Please check it.")
        user = db.execute(
            select(User).where(User.company_id == company.id).order_by(User.id)
        ).scalars().first()
        if user is None:
            raise ApiError(409, "facility_has_no_account", "This facility has no account to claim.")
        if user.accepted_terms_at is not None:
            raise ApiError(409, "facility_already_claimed", "This facility has already been claimed. Please log in.")
        if _username_taken(db, username, except_user_id=user.id):
            raise ApiError(409, "username_taken", "That username is taken. Please choose another.")
        user.username = username
        user.password_hash = hash_password(body.password)
        user.accepted_terms_at = now
        if body.contact_person:
            company.contact_person = body.contact_person
        if body.phone:
            company.phone = body.phone
    else:
        if _username_taken(db, username):
            raise ApiError(409, "username_taken", "That username is taken. Please choose another.")
        assert body.company_name and body.role and body.lat is not None and body.lon is not None
        company = Company(
            name=body.company_name.strip(),
            industrial_belt=body.industrial_belt,
            location=f"SRID=4326;POINT({body.lon} {body.lat})",
            contact_person=body.contact_person,
            phone=body.phone,
        )
        db.add(company)
        db.flush()
        user = User(
            company_id=company.id,
            username=username,
            password_hash=hash_password(body.password),
            role=body.role,
            accepted_terms_at=now,
        )
        db.add(user)

    db.commit()
    _set_auth_cookie(response, user.id)
    return user_out(db, user)


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)) -> UserOut:
    user = db.execute(
        select(User).where(User.username == body.username.strip().lower())
    ).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise ApiError(401, "wrong_credentials", "Wrong username or password")
    _set_auth_cookie(response, user.id)
    return user_out(db, user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> UserOut:
    return user_out(db, user)


@router.get("/session", response_model=SessionOut)
def session(user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)) -> SessionOut:
    """Public: lets the frontend ask "am I logged in?" without a 401 in the browser console."""
    return SessionOut(user=user_out(db, user) if user else None)


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    settings = get_settings()
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,  # type: ignore[arg-type]
    )
    return {"ok": True}


@router.get("/belts", response_model=list[BeltOut])
def belts(db: Session = Depends(get_db)) -> list[BeltOut]:
    """Public: industrial belts of the seeded facilities, for the signup location dropdown."""
    geom = cast(Company.location, Geometry)
    rows = db.execute(
        select(
            Company.industrial_belt,
            func.avg(func.ST_Y(geom)),
            func.avg(func.ST_X(geom)),
            func.count(Company.id),
        )
        .where(Company.facility_code.is_not(None), Company.industrial_belt.is_not(None))
        .group_by(Company.industrial_belt)
        .order_by(Company.industrial_belt)
    ).all()
    return [BeltOut(name=name, lat=float(lat), lon=float(lon), companies=n) for name, lat, lon, n in rows]
