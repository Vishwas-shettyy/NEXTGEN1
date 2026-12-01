// Mirrors backend/app/schemas.py. Keep the two in sync.

export type Role = "supplier" | "buyer" | "both";

export interface ApiErrorBody {
  error: { code: string; message: string };
}

export interface CompanyOut {
  id: number;
  facility_code: string | null;
  name: string;
  sector: string | null;
  industrial_belt: string | null;
  lat: number;
  lon: number;
  contact_person: string | null;
  phone: string | null;
}

export interface UserOut {
  id: number;
  username: string;
  role: Role;
  company: CompanyOut;
}

export interface SignupIn {
  username: string;
  password: string;
  accepted_terms: boolean;
  facility_code?: string | null;
  company_name?: string | null;
  role?: Role | null;
  lat?: number | null;
  lon?: number | null;
  industrial_belt?: string | null;
  contact_person?: string | null;
  phone?: string | null;
}

export interface LoginIn {
  username: string;
  password: string;
}

export interface SessionOut {
  user: UserOut | null;
}

export interface BeltOut {
  name: string;
  lat: number;
  lon: number;
  companies: number;
}

// ---------- Uploads (POST /uploads) ----------

export type DocumentKind = "supplier_sds" | "buyer_requirement";
export type ThresholdOp = "<=" | ">=" | "=";

/** value=null means "Not in document: please enter". */
export interface EvidencedValue {
  value: string | number | null;
  evidence: string | null;
  page: number | null;
  verified: boolean;
}

export interface PropertyOut {
  param: string;
  value: number;
  unit: string | null;
  evidence: string;
  page: number | null;
  verified: boolean;
}

export interface HazardOut {
  code: string | null;
  text: string;
  evidence: string;
  page: number | null;
  verified: boolean;
}

export interface ThresholdOut extends PropertyOut {
  op: ThresholdOp;
}

export interface DroppedField {
  field: string;
  reason: "missing_evidence" | "evidence_not_found" | "number_not_in_evidence" | "invalid_format";
}

export interface ExtractedFields {
  material_id: string;
  material_name: EvidencedValue;
  quantity_tpm: EvidencedValue;
  price_per_t?: EvidencedValue | null;
  properties?: PropertyOut[] | null;
  hazards?: HazardOut[] | null;
  max_delivered_price_per_t?: EvidencedValue | null;
  duration_months?: EvidencedValue | null;
  thresholds?: ThresholdOut[] | null;
}

export interface ExtractionOut {
  fields: ExtractedFields;
  dropped_fields: DroppedField[];
  coverage: number;
}

export interface UploadOut {
  document_id: number;
  kind: DocumentKind;
  filename: string;
  page_count: number;
  text_extracted: boolean;
  extraction: ExtractionOut;
  message: string | null;
}

// ---------- Publish (POST /listings, /requirements) ----------

export interface MaterialOut {
  id: string;
  name: string;
}

export interface PropertyIn {
  param: string;
  value: number;
  unit?: string | null;
}

export interface ThresholdIn extends PropertyIn {
  op: ThresholdOp;
}

export interface ListingIn {
  document_id: number;
  material_id: string;
  quantity_tpm: number;
  price_per_t: number;
  properties: PropertyIn[];
}

export interface RequirementIn {
  document_id: number;
  material_id: string;
  quantity_tpm: number;
  max_delivered_price_per_t: number;
  duration_months: number;
  thresholds: ThresholdIn[];
}

/** evidence=null means the company typed the value (not from the PDF). */
export interface StoredProperty {
  param: string;
  value: number;
  unit: string | null;
  evidence: string | null;
  page: number | null;
}

export interface StoredThreshold extends StoredProperty {
  op: ThresholdOp;
}

export interface StoredHazard {
  code: string | null;
  text: string;
  evidence: string;
  page: number | null;
}

export interface ListingOut {
  id: number;
  document_id: number | null;
  material_id: string;
  material_name: string;
  quantity_tpm: number | null;
  price_per_t: number | null;
  properties: StoredProperty[];
  hazards: StoredHazard[];
  status: string;
  filename: string | null;
}

export interface RequirementOut {
  id: number;
  document_id: number | null;
  material_id: string;
  material_name: string;
  quantity_tpm: number | null;
  max_delivered_price_per_t: number | null;
  duration_months: number | null;
  thresholds: StoredThreshold[];
  status: string;
  filename: string | null;
}
