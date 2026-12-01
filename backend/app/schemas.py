"""Request/response bodies. Mirrored in frontend/types/api.ts."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

Role = Literal["supplier", "buyer", "both"]

USERNAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{2,39}$"


class SignupIn(BaseModel):
    """Either claim a seeded facility (facility_code) or create a new company (company_name + lat/lon)."""

    username: str = Field(pattern=USERNAME_PATTERN)
    password: str = Field(min_length=8, max_length=72)  # bcrypt uses at most 72 bytes
    accepted_terms: bool

    # Claim path
    facility_code: str | None = None

    # New-company path
    company_name: str | None = Field(default=None, max_length=200)
    role: Role | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    industrial_belt: str | None = Field(default=None, max_length=200)
    contact_person: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _check_path(self) -> "SignupIn":
        if not self.accepted_terms:
            raise ValueError("Please accept the Terms and the 1% platform fee to continue.")
        if self.facility_code:
            return self
        missing = [
            label
            for label, value in (
                ("company name", (self.company_name or "").strip()),
                ("what you want to do (sell or buy)", self.role),
                ("location", self.lat is not None and self.lon is not None),
            )
            if not value
        ]
        if missing:
            raise ValueError("Please fill in: " + ", ".join(missing) + ".")
        return self


class LoginIn(BaseModel):
    username: str
    password: str


class CompanyOut(BaseModel):
    id: int
    facility_code: str | None
    name: str
    sector: str | None
    industrial_belt: str | None
    lat: float
    lon: float
    contact_person: str | None
    phone: str | None


class UserOut(BaseModel):
    id: int
    username: str
    role: Role
    company: CompanyOut


DocumentKind = Literal["supplier_sds", "buyer_requirement"]


class EvidencedValue(BaseModel):
    """One verified value. value=None means "Not in document: please enter"."""

    value: str | float | int | None
    evidence: str | None
    page: int | None
    verified: bool


class PropertyOut(BaseModel):
    param: str
    value: float
    unit: str | None
    evidence: str
    page: int | None
    verified: bool


class HazardOut(BaseModel):
    code: str | None
    text: str
    evidence: str
    page: int | None
    verified: bool


class ThresholdOut(BaseModel):
    param: str
    op: Literal["<=", ">=", "="]
    value: float
    unit: str | None
    evidence: str
    page: int | None
    verified: bool


class DroppedField(BaseModel):
    """A value the AI proposed that failed verification. The value itself is never returned."""

    field: str
    reason: Literal["missing_evidence", "evidence_not_found", "number_not_in_evidence", "invalid_format"]


class ExtractedFields(BaseModel):
    material_id: str
    material_name: EvidencedValue
    quantity_tpm: EvidencedValue
    # supplier_sds
    price_per_t: EvidencedValue | None = None
    properties: list[PropertyOut] | None = None
    hazards: list[HazardOut] | None = None
    # buyer_requirement
    max_delivered_price_per_t: EvidencedValue | None = None
    duration_months: EvidencedValue | None = None
    thresholds: list[ThresholdOut] | None = None


class ExtractionOut(BaseModel):
    fields: ExtractedFields
    dropped_fields: list[DroppedField]
    coverage: float


class UploadOut(BaseModel):
    document_id: int
    kind: DocumentKind
    filename: str
    page_count: int
    text_extracted: bool
    extraction: ExtractionOut
    # Shown to the user when values must be typed in by hand (scanned PDF / AI unavailable).
    message: str | None


class SessionOut(BaseModel):
    user: UserOut | None


class BeltOut(BaseModel):
    name: str
    lat: float
    lon: float
    companies: int


# ---------- Publish (wizard step ③) ----------
# The client sends only the values. Evidence is never accepted from the client: the server copies it
# from the document's verified extraction when the value is unchanged, else stores evidence=null
# ("typed by the user").

ThresholdOp = Literal["<=", ">=", "="]


class MaterialOut(BaseModel):
    id: str
    name: str


class PropertyIn(BaseModel):
    param: str = Field(min_length=1, max_length=100)
    value: float
    unit: str | None = Field(default=None, max_length=30)


class ThresholdIn(PropertyIn):
    op: ThresholdOp


class ListingIn(BaseModel):
    document_id: int
    material_id: str
    quantity_tpm: float = Field(gt=0, le=10_000_000)
    price_per_t: float = Field(ge=-10_000_000, le=10_000_000)  # negative = the supplier pays a gate fee
    properties: list[PropertyIn] = Field(default_factory=list, max_length=50)


class RequirementIn(BaseModel):
    document_id: int
    material_id: str
    quantity_tpm: float = Field(gt=0, le=10_000_000)
    max_delivered_price_per_t: float = Field(ge=-10_000_000, le=10_000_000)
    duration_months: int = Field(ge=1, le=120)
    thresholds: list[ThresholdIn] = Field(default_factory=list, max_length=50)


class StoredProperty(BaseModel):
    param: str
    value: float
    unit: str | None
    evidence: str | None
    page: int | None


class StoredThreshold(StoredProperty):
    op: ThresholdOp


class StoredHazard(BaseModel):
    code: str | None
    text: str
    evidence: str
    page: int | None


class ListingOut(BaseModel):
    id: int
    document_id: int | None
    material_id: str
    material_name: str
    quantity_tpm: float | None
    price_per_t: float | None
    properties: list[StoredProperty]
    hazards: list[StoredHazard]
    status: str
    filename: str | None


class RequirementOut(BaseModel):
    id: int
    document_id: int | None
    material_id: str
    material_name: str
    quantity_tpm: float | None
    max_delivered_price_per_t: float | None
    duration_months: int | None
    thresholds: list[StoredThreshold]
    status: str
    filename: str | None


# ---------- Matches (GET /matches/mine) ----------


class SpecFitItem(BaseModel):
    param: str
    op: ThresholdOp
    required: float
    unit: str | None
    supplier_value: float | None
    supplier_unit: str | None
    status: Literal["meets", "does_not_meet", "missing"]
    note: str | None = None


class OtherCompany(BaseModel):
    id: int
    name: str
    industrial_belt: str | None


class MatchCardOut(BaseModel):
    """One recommendation card. perspective="buyer": the other company is the supplier, and the reverse.
    A supplier never sees the buyer's max price or headroom (CODE.md §7: each side sees only its own numbers)."""

    match_id: int
    perspective: Literal["buyer", "supplier"]
    listing_id: int
    requirement_id: int
    material_id: str
    material_name: str
    other_company: OtherCompany
    score: int
    reasons: list[str]
    spec_fit: list[SpecFitItem]
    road_km: float | None
    duration_min: float | None
    distance_method: Literal["osrm", "approx"] | None
    freight_rate: float | None
    price_per_t: float | None
    delivered_per_t: float | None
    headroom_per_t: float | None  # buyer only
    max_delivered_price_per_t: float | None  # buyer only
    supply_tpm: float | None
    need_tpm: float | None
    # 'team_input' → UI label "Team input: not confirmed by the company" (RULES.md §5.1)
    listing_source: str | None
    requirement_source: str | None
