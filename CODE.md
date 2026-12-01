# CODE.md: SymbioMatch Technical Specification (v2)

> Single source of truth. Read with `RULES.md`. If code and spec disagree, fix one; never leave the mismatch.

---

## 1. Architecture

```mermaid
flowchart LR
    S[Supplier laptop] --> FE[Next.js web app]
    B[Buyer laptop] --> FE
    FE -->|REST + JWT, polling every 3s| API[FastAPI backend]
    API --> DB[(PostgreSQL + PostGIS)]
    API --> FS[(Uploaded PDFs)]
    API --> PDF[PDF text extraction: PyMuPDF]
    PDF --> EXT[LLM field extraction]
    EXT --> VER[Evidence verifier: code]
    API --> MATCH[Matching engine: code]
    MATCH --> OSRM[OSRM road routes]
    FE --> MAP[MapLibre + OSM tiles]
```

**The key loop:** upload PDF → extract text → LLM proposes fields with quotes → **code verifies the quotes** → user confirms → publish → matching runs → recommendations appear on the other side's dashboard within 3 s.

---

## 2. Repository structure

```
symbiomatch/
├── RULES.md  CLAUDE.md  CODE.md  PROMPTS.md  README.md
├── docker-compose.yml              # postgis for local dev
├── .env.example
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py  config.py  db.py  models.py  schemas.py  deps.py (auth dependency)
│   │   ├── routers/
│   │   │   ├── auth.py             # signup, login, me
│   │   │   ├── uploads.py          # upload PDF → extraction draft
│   │   │   ├── listings.py         # supplier by-products (confirm/publish/list)
│   │   │   ├── requirements.py     # buyer requirements (confirm/publish/list)
│   │   │   ├── matches.py          # recommendations for me
│   │   │   ├── requests.py         # interest requests: create/accept/decline
│   │   │   ├── chat.py             # conversations, messages, offers
│   │   │   ├── deals.py            # deal summary
│   │   │   ├── inbox.py            # polling endpoint: counts + latest events
│   │   │   └── map.py              # GeoJSON of facilities + matches
│   │   ├── services/
│   │   │   ├── pdf_text.py         # PyMuPDF text per page + line numbers
│   │   │   ├── llm_client.py       # single LLM wrapper
│   │   │   ├── extract.py          # prompts + Pydantic parsing
│   │   │   ├── verify.py           # evidence verification (anti-hallucination)
│   │   │   ├── matching.py         # filter, spec-fit, score, reasons
│   │   │   ├── routing.py          # OSRM + fallback
│   │   │   ├── cost.py             # delivered cost, headroom
│   │   │   └── fees.py             # deal value + platform fee
│   │   └── data/
│   │       ├── materials_reference.json
│   │       ├── facilities.json     # the team's GIS JSON (unchanged)
│   │       └── seed.py
│   └── tests/
└── frontend/
    ├── app/
    │   ├── (auth)/login/page.tsx  (auth)/signup/page.tsx
    │   ├── dashboard/page.tsx              # role-aware home
    │   ├── supplier/upload/page.tsx        # 3-step wizard
    │   ├── supplier/materials/page.tsx     # my by-products
    │   ├── buyer/upload/page.tsx           # 3-step wizard
    │   ├── buyer/recommendations/page.tsx  # ranked matches + mini map
    │   ├── requests/page.tsx               # supplier: incoming interest
    │   ├── chat/[conversationId]/page.tsx  # chat + offers
    │   ├── deals/[dealId]/page.tsx         # deal summary + fee
    │   ├── map/page.tsx                    # GIS map
    │   └── terms/page.tsx                  # T&C + fee + refund (P1)
    ├── components/  (UploadDropzone, ExtractionReview, EvidenceQuote, MatchCard, SpecFitTable,
    │                 CostBreakdown, StatusBadge, OfferCard, ChatThread, InboxBell, MapView, Stepper, Toast)
    ├── lib/api.ts  lib/useInbox.ts (3s polling hook)
    └── types/api.ts
```

---

## 3. Database (PostgreSQL + PostGIS)

```sql
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE companies (
  id SERIAL PRIMARY KEY,
  facility_code TEXT UNIQUE,                 -- 'FAC-01' from facilities.json (nullable for new sign-ups)
  name TEXT NOT NULL, sector TEXT, industrial_belt TEXT,
  location GEOGRAPHY(POINT,4326) NOT NULL,
  contact_person TEXT, phone TEXT, email TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX companies_loc_gix ON companies USING GIST(location);

CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  company_id INT REFERENCES companies(id) NOT NULL,
  username TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT CHECK (role IN ('supplier','buyer','both')) NOT NULL,
  accepted_terms_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE documents (                      -- every uploaded PDF
  id SERIAL PRIMARY KEY,
  user_id INT REFERENCES users(id), kind TEXT CHECK (kind IN ('supplier_sds','buyer_requirement')),
  filename TEXT, storage_path TEXT, page_count INT,
  text_extracted BOOLEAN,                     -- false = scanned / no text layer
  raw_text JSONB,                             -- [{page, lines:[...]}]
  extraction JSONB,                           -- verified draft shown on the review screen
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE listings (                       -- supplier by-products
  id SERIAL PRIMARY KEY, company_id INT REFERENCES companies(id), document_id INT REFERENCES documents(id),
  material_id TEXT NOT NULL, material_name TEXT NOT NULL,
  quantity_tpm NUMERIC, price_per_t NUMERIC,  -- price may be negative (gate fee)
  properties JSONB DEFAULT '[]',              -- [{param, value, unit, evidence, page}]
  hazards JSONB DEFAULT '[]',                 -- [{code, text, evidence, page}]
  tier TEXT DEFAULT 'TIER_1_DIRECT',
  source TEXT CHECK (source IN ('pdf','team_input')) DEFAULT 'pdf',
  status TEXT CHECK (status IN ('draft','published','paused')) DEFAULT 'draft',
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE requirements (                   -- buyer needs
  id SERIAL PRIMARY KEY, company_id INT REFERENCES companies(id), document_id INT REFERENCES documents(id),
  material_id TEXT NOT NULL, material_name TEXT NOT NULL,
  quantity_tpm NUMERIC, max_delivered_price_per_t NUMERIC, duration_months INT DEFAULT 12,
  thresholds JSONB DEFAULT '[]',              -- [{param, op:'<='|'>='|'=', value, unit, evidence, page}]
  source TEXT CHECK (source IN ('pdf','team_input')) DEFAULT 'pdf',
  status TEXT DEFAULT 'draft', created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE matches (                        -- computed, cached
  id SERIAL PRIMARY KEY, listing_id INT REFERENCES listings(id), requirement_id INT REFERENCES requirements(id),
  road_km NUMERIC, duration_min NUMERIC, distance_method TEXT, freight_rate NUMERIC,
  delivered_per_t NUMERIC, headroom_per_t NUMERIC, spec_fit JSONB, score INT, reasons JSONB,
  created_at TIMESTAMPTZ DEFAULT now(), UNIQUE(listing_id, requirement_id)
);

CREATE TABLE interest_requests (
  id SERIAL PRIMARY KEY, match_id INT REFERENCES matches(id), buyer_user_id INT REFERENCES users(id),
  message TEXT, status TEXT CHECK (status IN ('pending','accepted','declined')) DEFAULT 'pending',
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE conversations (
  id SERIAL PRIMARY KEY, request_id INT UNIQUE REFERENCES interest_requests(id),
  supplier_company_id INT, buyer_company_id INT, listing_id INT, requirement_id INT,
  status TEXT CHECK (status IN ('open','deal_confirmed','closed')) DEFAULT 'open',
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE messages (
  id SERIAL PRIMARY KEY, conversation_id INT REFERENCES conversations(id), sender_user_id INT REFERENCES users(id),
  kind TEXT CHECK (kind IN ('text','offer','system')) DEFAULT 'text',
  body TEXT, offer JSONB,                     -- {price_per_t, quantity_tpm, duration_months, delivery_terms}
  offer_status TEXT CHECK (offer_status IN ('open','accepted','declined','countered')),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE deals (
  id SERIAL PRIMARY KEY, conversation_id INT UNIQUE REFERENCES conversations(id), offer_message_id INT,
  price_per_t NUMERIC, quantity_tpm NUMERIC, duration_months INT,
  deal_value NUMERIC, fee_pct NUMERIC, fee_amount NUMERIC, fee_payer TEXT DEFAULT 'buyer',
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE ai_logs (id SERIAL PRIMARY KEY, document_id INT, model TEXT, prompt TEXT, response TEXT,
  valid BOOLEAN, dropped_fields JSONB, created_at TIMESTAMPTZ DEFAULT now());
```

---

## 4. Seed data (`seed.py`)

- Read `facilities.json` (the team's GIS file). For each facility create a **company** (name, sector, belt, location from lat/lon) and **one user** with `username = facility id in lowercase` (e.g. `fac-08`), a password from `SEED_PASSWORD` in env, and role = facility role.
- **Do NOT auto-create listings/requirements from the JSON by default.** The live demo creates them by uploading real PDFs.
- Optional flag `--with-team-listings`: also create listings/requirements from the JSON's `supplies`/`demands` with `source='team_input'` (labelled in the UI), so the map and recommendations look full.
- `materials_reference.json` uses the **same IDs as facilities.json**:

| id | name | example synonyms (extend as needed) |
|---|---|---|
| MAT-ASH-01 | Boiler fly ash | fly ash, pulverised fuel ash, PFA, coal ash, biomass ash, boiler ash |
| MAT-BIO-01 | Biomass fuel | bagasse, husk, rice husk, agro residue, coffee grounds, tea dust |
| MAT-PAP-01 | Cartons & kraft paper | corrugated, OCC, kraft, carton, paper scrap |
| MAT-MET-01 | Steel scrap | steel scrap, turnings, swarf, offcuts, stamping skeleton, HMS |
| MAT-RUB-01 | Rubber trim & rejects | vulcanized rubber, rubber scrap, trim, curing rejects |
| MAT-RUB-02 | Reclaim rubber | reclaim rubber, devulcanized rubber |
| MAT-PCB-01 | Bare PCBs | PCB, printed circuit board, laminate trim |
| MAT-HAZ-01 | Co-processing residue (regulated) | spent carbon, distillation residue, resin residue |
| MAT-HAZ-02 | Spent copper etchant (regulated) | spent etchant, copper etchant |

---

## 5. PDF → fields pipeline (the core feature)

### 5.1 Text extraction (`services/pdf_text.py`)
- PyMuPDF: for each page, `page.get_text("text")` → split into lines → keep `{page, line_no, text}`.
- If the total text is < 50 characters → `text_extracted=false` → the UI says: *"This PDF looks scanned, so we can't read it automatically. Please enter the values manually."* (OCR is P2.)
- Max upload 15 MB; PDF MIME only.

### 5.2 LLM extraction (`services/extract.py`): temperature 0, JSON only

**Supplier SDS / test report prompt**
```
SYSTEM: You extract data from an industrial by-product document (SDS, test report or certificate of analysis).
Return JSON only, matching the schema. Rules:
- Only extract values that are written in the DOCUMENT TEXT.
- For EVERY value, copy the exact supporting text into "evidence" (max 200 chars) and give its page number.
- If a value is not in the document, use null. Never estimate, convert or invent values.
- material_id must be one of: {ALLOWED_IDS_WITH_NAMES_AND_SYNONYMS} or "unknown".
- Do not judge safety or suitability.
SCHEMA:
{ "material_id": str, "material_name": {"value": str|null, "evidence": str|null, "page": int|null},
  "quantity_tpm": {"value": number|null, "evidence":..., "page":...},
  "price_per_t": {"value": number|null, "evidence":..., "page":...},
  "properties": [{"param": str, "value": number, "unit": str|null, "evidence": str, "page": int}],
  "hazards": [{"code": str|null, "text": str, "evidence": str, "page": int}] }
DOCUMENT TEXT (page-tagged):
[p1] ...
```

**Buyer requirement prompt**: the same rules, with schema:
```
{ "material_id", "material_name", "quantity_tpm", "max_delivered_price_per_t", "duration_months",
  "thresholds": [{"param": str, "op": "<="|">="|"=", "value": number, "unit": str|null, "evidence": str, "page": int}] }
```

Long PDFs: send the first ~12,000 characters, prioritising lines containing keywords (composition, %, SiO2, LOI, moisture, hazard, H3, quantity, tonnes, price, ₹, Rs).

### 5.3 Evidence verification (`services/verify.py`): the anti-hallucination gate
```
norm(s) = lowercase, collapse whitespace, unify unicode dashes/subscripts (SiO₂→sio2), strip "*"
for each extracted field with a value:
    1. evidence must be non-empty
    2. norm(evidence) must be a substring of norm(full text of the stated page)
       (fallback: of the full document; then record the page where it was found)
    3. for numeric values: the number (allowing "58", "58.0", "58,000" formats) must appear inside the evidence
    4. material_id must be in the allowed list, else "unknown"
    pass → keep, with verified=true
    fail → drop the value, add to dropped_fields with the reason
Return {fields, dropped_fields, coverage: kept/total}
```
Tests: a fabricated quote is dropped; a number missing from its quote is dropped; a correct field is kept; a wrong material id → unknown.

### 5.4 Review screen (step ② of the wizard)
Two columns. **Left:** PDF preview (an `<iframe>` of the stored file, or the page text with the evidence lines highlighted). **Right:** the extracted fields as editable inputs. Each field shows a small grey **evidence quote with its page number**; clicking it scrolls to and highlights the line. Missing fields are shown in amber: *"Not in document: please enter."* Quantity and price can always be typed. Big orange button: **Confirm & publish**.

---

## 6. Matching (`services/matching.py`): deterministic

Runs when a listing or requirement is **published**, for all opposite-side published items with the **same material_id**, excluding the same company.

1. **Distance:** OSRM `GET {OSRM_URL}/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=false` → km, minutes. Timeout 5 s, cached. Fallback haversine × 1.3, `method='approx'`.
2. **Cost:** `freight = km × FREIGHT_RATE` (env, default 4 ₹/t-km); `delivered = price_per_t + freight` (price null → delivered null).
3. **Headroom:** `max_delivered_price_per_t − delivered` (null if either is missing).
4. **Spec-fit:** for each buyer threshold, find the supplier property with the same normalized param (alias map: `loi|loss on ignition`, `moisture|moisture content`, `sio2|silica`, ...). Compare using the op → `meets` / `does_not_meet` / `missing`.
5. **Score (0–100):**
   | Part | Points |
   |---|---|
   | Spec-fit | 35 × (meets / total thresholds); 35 × 0.5 if there are no thresholds |
   | Price | 25 if headroom ≥ 0; else 0; 12 if unknown |
   | Quantity | 20 × min(1, supply / need) |
   | Distance | 20 × max(0, 1 − km/150) |
   Any `does_not_meet` → score capped at 40, with the reason shown.
6. **Reasons** (plain English, shown on the card): "Same material: Boiler fly ash", "Meets 3 of 3 of your requirements", "Estimated ₹489/t delivered, ₹861 below your max", "Covers 64% of your monthly need", "22 km by road".
7. Upsert into `matches`.

---

## 7. Deal flow

```
Buyer: Recommendations → [I'm interested] (optional note) → interest_request = pending
Supplier: Requests page (🔔) → [Accept] → conversation created (system message: "Chat opened")
                             → [Decline] → buyer sees "Supplier declined"
Both: Chat → text messages + [Make an offer] → OfferCard {price_per_t, quantity_tpm, duration_months, delivery_terms}
Other side: [Accept] / [Counter] (opens a pre-filled offer form) / [Decline]
Offer accepted → deal created → conversation.status = deal_confirmed → both redirected to /deals/{id}
```

**Fees (`services/fees.py`)**
```
deal_value = |price_per_t| × quantity_tpm × duration_months
fee_amount = deal_value × FEE_PCT / 100     # FEE_PCT = 1 (env), payer = buyer (env FEE_PAYER)
```
The Deal page shows the agreed terms, both companies, the route/distance, the cost breakdown, the fee line *"Platform fee 1% = ₹X, paid by buyer (prototype: no payment processed)"*, next steps (sample testing, permits, transport booking) and a disclaimer. Print / Save as PDF via the browser's print.

**Win-Win price bar (P1):** inside the chat, a bar from ₹0 (or the supplier's floor) to the buyer's break-even (`max_delivered − freight`) with the current offer marked. Each side sees only its own private numbers.

---

## 8. API (prefix `/api`, JWT required unless marked)

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/signup` *(public)* | {company_name, username, password, role, lat, lon, contact_person, phone} or {facility_code} to claim a seeded facility; must accept terms |
| POST | `/auth/login` *(public)* | → JWT |
| GET | `/auth/me` | user + company |
| POST | `/uploads` | multipart PDF + kind → {document_id, text_extracted, extraction{fields, dropped_fields}} |
| POST | `/listings` | from a confirmed review {document_id, fields…} → publish → triggers matching |
| GET | `/listings/mine` | |
| POST | `/requirements` | same for buyers |
| GET | `/requirements/mine` | |
| GET | `/matches/mine` | buyer: matches for my requirements; supplier: interested-buyer view |
| POST | `/requests` | {match_id, message} |
| POST | `/requests/{id}/accept` · `/decline` | supplier only |
| GET | `/conversations` · `/conversations/{id}/messages?after_id=` | |
| POST | `/conversations/{id}/messages` | {kind:'text', body} or {kind:'offer', offer} |
| POST | `/offers/{message_id}/accept` · `/decline` | other party only |
| GET | `/deals/{id}` | |
| GET | `/inbox` | {new_matches, pending_requests, unread_messages, open_offers, latest_events[]}, polled every 3 s |
| GET | `/map` | GeoJSON facilities + published listings/requirements + match lines |
| GET | `/documents/{id}/file` | stream the PDF (owner or matched counterparty only) |

---

## 9. Screens (easy-mode design)

**Sign up (1 page):** "I want to… [Sell a by-product] [Buy material]" (big toggle cards) → company name → pick location (search an industrial area, or click the map) → contact person + phone → username + password → ☑ I accept the Terms & 1% fee → **Create account**.

**Supplier dashboard**
```
Hi, South India Paper Mills 👋                         🔔 2
┌─────────────────────────────────────────────────────────┐
│  👉 Next step: 2 buyers are interested in your fly ash   │
│                      [ View requests ]                   │
└─────────────────────────────────────────────────────────┘
[ + Upload a by-product PDF ]   (big orange button)
My by-products        Interested buyers     Chats      Deals
Fly ash · 140 t/mo    2 waiting ●           1 open     0
```

**Supplier upload wizard:** `① Upload PDF → ② Check details → ③ Publish`. ① a drag-and-drop zone ("Drop your SDS or test report here"). ② two columns: PDF | fields with evidence. ③ "Published ✓. We're finding buyers…" → shows the match count.

**Buyer dashboard:** the same layout, with **[ + Upload your requirement PDF ]** and a "Recommended for you" list (top 3 cards) plus a link to the map.

**Recommendation card**
```
┌───────────────────────────────────────────────┐
│ Boiler fly ash · Bannari Amman Sugars          │
│ ✅ Meets 3 of 3 of your requirements            │
│ 🛣 22 km by road · ~35 min                      │
│ 💰 ₹489/t estimated delivered (₹861 below max)  │
│ 📦 320 t/month (covers 64% of your need)        │
│ [ I'm interested ]    View details ›           │
└───────────────────────────────────────────────┘
```

**Chat:** a WhatsApp-style thread; the top bar shows the material, the other company and the status badge; **[ Make an offer ]** opens a 4-field form; offers render as cards with Accept / Counter / Decline.

**Map:** port the team's `SymbioMatch_GIS_Map.html` logic into `components/MapView.tsx`, reading from `/api/map`.

---

## 10. Environment (`.env.example`)

```
DATABASE_URL=postgresql+psycopg://symbio:symbio@localhost:5432/symbio
JWT_SECRET=change-me
SEED_PASSWORD=change-me
OSRM_URL=https://router.project-osrm.org
FREIGHT_RATE=4
FEE_PCT=1
FEE_PAYER=buyer
LLM_PROVIDER=
LLM_API_KEY=
LLM_MODEL=
UPLOAD_DIR=./uploads
NEXT_PUBLIC_API_URL=http://localhost:8000/api
```

---

## 11. Tests (minimum)

| Area | Cases |
|---|---|
| verify | fabricated evidence dropped · number not in quote dropped · valid field kept · bad material id → unknown |
| pdf_text | text PDF → lines; empty/scanned → text_extracted false |
| matching | same material only · same company excluded · spec op logic (<=, >=) · does_not_meet caps the score · reasons present |
| routing | OSRM mocked OK · timeout → approx |
| cost/fees | 22 km × 4 + 400 = 488 · null price → null · fee 1% of |price| × qty × months · negative price handled |
| auth | wrong password 401 · user A cannot read user B's chat |
| flow | request → accept → message → offer → accept → deal exists |
