# PROMPTS.md: Build SymbioMatch Step by Step (v2)

> Put `RULES.md` (also copied as `CLAUDE.md` / `.cursorrules`), `CODE.md` and your GIS file (as `backend/app/data/facilities.json`) in the repo first.
> Paste **one prompt at a time**. Don't move on until the **✅ Check** passes. If the AI says "done" without proof, use the verify prompts at the bottom.

## Order & owners

| # | Phase | Owner | What you can show after it |
|---|---|---|---|
| 0 | Skeleton + deploy check | A + B | App opens on all 4 laptops |
| 1 | Database + seed facilities | A | 15 companies in the DB |
| 2 | Accounts (sign up / log in) | A (API) + B (pages) | Each company logs in |
| 3 | PDF upload → extraction → verify | A + C | Real PDF → fields with evidence |
| 4 | Review & publish wizard (supplier + buyer) | B | 3-step upload works |
| 5 | Matching engine | A | Matches with reasons in the DB |
| 6 | Dashboards + recommendations + polling | B | Buyer sees recommendations live |
| 7 | Interest → accept → chat → offers → deal + fee | A + B | **Full live negotiation demo** |
| 8 | GIS map inside the app | C | Map page |
| 9 | Terms & fee page, polish, deploy, rehearsal | all | Final demo |
| later | FAQ, help, chatbot | — | — |

**A** = backend, **B** = frontend, **C** = data/AI/testing (collects the PDFs, tests extraction, writes the demo script).

---

## Phase 0: Skeleton

```
Read RULES.md and CODE.md fully first.
TASK: Create the repo structure from CODE.md §2.
- docker-compose.yml with postgis/postgis:15 (db/user/pass: symbio), port 5432.
- backend: FastAPI app, GET /api/health → {"status":"ok"}, CORS for http://localhost:3000 and the FRONTEND_URL env var, config via pydantic-settings, pinned requirements.txt (fastapi, uvicorn, sqlalchemy, psycopg, geoalchemy2, pydantic-settings, passlib[bcrypt], python-jose or pyjwt, python-multipart, pymupdf, httpx, pytest).
- frontend: Next.js App Router + TypeScript strict + Tailwind. A layout with the brand colours (RULES §7), a top bar with logo text "SymbioMatch", and the empty pages listed in CODE.md §2.
- .env.example from CODE.md §10; README with run steps.
Don't implement features yet.
✅ CHECK: docker compose up -d OK; curl localhost:8000/api/health OK; npm run dev → pages load with no console errors. Show the outputs.
End with the RULES §2 summary block.
```

---

## Phase 1: Database + seed

```
Context: Phase 0 works. Read CODE.md §3 and §4.
TASK:
1. Create all tables from CODE.md §3 (SQLAlchemy models + create_all, or one SQL migration). Include the GIST index.
2. backend/app/data/materials_reference.json with the 9 materials and synonyms from CODE.md §4 (the IDs must match facilities.json).
3. seed.py: read facilities.json → create a company + one user per facility (username = facility id lowercase, password from SEED_PASSWORD, role from the file). Idempotent. Optional flag --with-team-listings creates listings/requirements from supplies/demands with source='team_input' and status='published'.
✅ CHECK: run the seed twice → still 15 companies and 15 users; SELECT a company → correct lat/lon; with the flag → 22 listings and 7 requirements. Show the query outputs.
Summary block.
```

---

## Phase 2: Accounts

```
Context: Read CODE.md §8 (auth rows) and §9 (Sign up) and RULES §1 (ease of use).
BACKEND: POST /auth/signup, POST /auth/login, GET /auth/me. bcrypt hashing, JWT (24h), a get_current_user dependency, role checks. Signup either claims a seeded facility (facility_code + new password) or creates a new company (name, lat/lon, contact). accepted_terms_at is required.
FRONTEND:
- /signup: ONE page. Two big cards "I want to sell a by-product" / "I want to buy material" → company name → location (a dropdown of the seeded industrial belts + "Pick on map") → contact person + phone → username + password (show/hide) → ☑ "I accept the Terms and the 1% platform fee on confirmed deals" (link to /terms) → [Create account].
- /login: username + password + a big button. Friendly error "Wrong username or password".
- After login → /dashboard. A logout button in the top bar.
- Store the token safely (httpOnly cookie preferred; else memory + localStorage with a clear note).
✅ CHECK: create an account in browser 1 and log in with a seeded account in browser 2 (incognito); /auth/me returns the right company in each. A wrong password shows the friendly error. Tests: wrong password → 401; no token → 401.
Summary block.
```

---

## Phase 3: PDF upload → extraction → evidence verification (CORE)

```
Context: Read CODE.md §5 completely and RULES §3. This is the most important feature. Anti-hallucination is mandatory.
TASK:
1. services/pdf_text.py: PyMuPDF text per page as lines; detect scanned/no-text PDFs (< 50 chars total).
2. services/llm_client.py: complete_json(system, user, schema) with temperature 0, one retry on invalid JSON, logging to ai_logs. If no API key → return None.
3. services/extract.py: the two prompts from CODE.md §5.2 (supplier, buyer), the allowed material list injected from materials_reference.json, keyword-prioritised truncation for long PDFs.
4. services/verify.py: EXACTLY the algorithm in CODE.md §5.3. Drop any value whose evidence is not found in the PDF text or whose number isn't in its evidence. Return fields + dropped_fields + coverage.
5. POST /uploads (multipart: file, kind): validate PDF ≤ 15 MB → save to UPLOAD_DIR with a uuid name → text → (if text) extract → verify → store documents.extraction → return it. If scanned or the LLM fails → return empty fields with a message so the user can fill them manually.
6. GET /documents/{id}/file streams the PDF to its owner.
7. Tests (mock the LLM): fabricated quote dropped; number-not-in-quote dropped; valid kept; invalid material id → "unknown"; scanned PDF → text_extracted false.
CONSTRAINTS: Never return an LLM value that didn't pass verify.py. No safety words.
✅ CHECK: upload 2 of our REAL supplier PDFs and 1 REAL buyer PDF via curl; show the returned JSON (fields with evidence + any dropped fields). Then show pytest output.
Summary block.
```

> 💡 Person C: run every PDF you collected through this endpoint now. Note which fields are found and which are dropped. If a PDF is scanned, swap it for a text PDF for the demo.

---

## Phase 4: Upload wizard (supplier + buyer)

```
Context: /uploads works. Read CODE.md §5.4 and §9 and RULES §1. Ease of use is the top priority.
TASK: Build ONE reusable wizard used by /supplier/upload (kind=supplier_sds) and /buyer/upload (kind=buyer_requirement):
- A Stepper "① Upload → ② Check details → ③ Publish" always visible.
- Step ①: a large drag-and-drop zone ("Drop your PDF here or Choose file"), a progress indicator while reading ("Reading your document… usually 5–15 seconds").
- Step ②: left = PDF preview (iframe from /documents/{id}/file); right = editable fields. Each field shows its evidence quote + page in small grey text (component EvidenceQuote). Missing fields are amber: "Not in document: please enter". Supplier must have: material (dropdown of the 9 materials, pre-selected), quantity t/month, price ₹/t (allow negative with the helper "negative = you pay a gate fee"). Buyer must have: material, quantity t/month, max delivered price ₹/t, duration months, requirement thresholds (editable rows: parameter, ≤/≥/=, value, unit).
- Step ③: [Confirm & publish] → POST /listings or /requirements → success screen "Published ✓. Finding matches…" with a button to the dashboard.
- Scanned-PDF path: skip straight to an empty manual form with a friendly message.
✅ CHECK: a teammate who has never seen the app publishes a real PDF without help in under 2 minutes. Record what confused them and fix it. Show the published row in the DB.
Summary block.
```

---

## Phase 5: Matching engine

```
Context: Listings and requirements can be published. Read CODE.md §6.
TASK: services/routing.py (OSRM + cache + approx fallback), services/cost.py, services/matching.py exactly per CODE.md §6 (spec-fit with a param alias map, score, plain-English reasons, upsert into matches). Trigger matching on every publish (FastAPI BackgroundTasks is fine). GET /matches/mine returns cards for the current user (buyer: by requirement; supplier: which buyers match their listings).
Tests: same material only; same company excluded; <= and >= logic; does_not_meet caps the score at 40; OSRM mocked + timeout fallback; cost 22 km × 4 + 400 = 488.
✅ CHECK: run the seed with --with-team-listings, publish one real PDF, and show GET /matches/mine JSON for a buyer (score, reasons, delivered, headroom, spec_fit). Show pytest output.
Summary block.
```

---

## Phase 6: Dashboards, recommendations, live updates

```
Context: Read CODE.md §9 and RULES §1.
TASK:
- GET /inbox (CODE.md §8) + the frontend hook useInbox() polling every 3 s; InboxBell shows the total with a dropdown of latest events.
- /dashboard is role-aware: greeting, a "👉 Next step" banner computed from state (no uploads → upload; pending requests → view requests; new matches → view; open offer → respond), one big orange primary button, and 4 summary tiles (My items, Matches/Interested buyers, Chats, Deals).
- /buyer/recommendations: a list of MatchCards (CODE.md §9 design) sorted by score + a mini map; "View details" expands the SpecFitTable (param | your requirement | supplier value + evidence | ✅/❌/⚠️) and the CostBreakdown with an ⓘ tooltip for the formula. Labels per RULES §5.
- When new matches arrive via polling, show a toast "New match found 🎉" and highlight the card.
✅ CHECK: two browsers. In A (supplier) publish a PDF; within ~3 s browser B (buyer) shows a toast + a new card without a manual refresh.
Summary block.
```

---

## Phase 7: Interest → chat → offers → deal (the demo moment)

```
Context: Read CODE.md §7 and §8.
BACKEND: requests (create/accept/decline, supplier-only accept), conversations, messages (?after_id= for polling), offers (accept/decline by the OTHER party only; counter = a new offer marking the old one 'countered'), deal creation via services/fees.py, GET /deals/{id}. Each event appears in /inbox. Authorization: only the two companies can read a conversation.
FRONTEND:
- MatchCard [I'm interested] → a small modal with an optional note → "Request sent ✓". The card badge becomes "Waiting for supplier".
- /requests (supplier): cards showing the buyer company, material, quantity, distance and note, with [Accept] [Decline].
- /chat/[id]: a WhatsApp-style thread, polling every 3 s, Enter to send; a top bar with the material, other company and StatusBadge; [Make an offer] → a 4-field form (price ₹/t, quantity t/month, duration months, delivery terms); OfferCard with [Accept] [Counter] [Decline] for the receiver and "Waiting for reply" for the sender.
- On accept: a system message "🎉 Deal confirmed" → both users are redirected to /deals/[id]: terms, both companies, distance, cost breakdown, the fee line "Platform fee 1% = ₹X · paid by buyer · prototype: no payment processed", next steps (sample testing, permits/authorisation for regulated materials, transport booking), disclaimer, a [Print / Save PDF] button.
Tests: the full flow test from CODE.md §11; user C cannot read the A–B chat; a sender cannot accept their own offer.
✅ CHECK: on two laptops: interest → accept → 3 messages → offer → counter → accept → both see the deal page with the correct fee. Show the fee math.
Summary block.
```

---

## Phase 8: GIS map in the app

```
Context: We have a working standalone map, SymbioMatch_GIS_Map.html (MapLibre + OSM + OSRM, match cards, freight-rate input). Read it first.
TASK: GET /api/map returns GeoJSON (facilities with role/sector, published listings & requirements, match lines with delivered/headroom). Port the standalone map into components/MapView.tsx + /map: the same colours, legend, popups, filters, freight-rate input, click → OSRM road route. Pins for the logged-in user's own company get a ★. Keep the data note and the OSM attribution.
✅ CHECK: the map shows all 15 facilities; a newly published listing appears after a refresh; clicking a match draws the road route.
Summary block.
```

---

## Phase 9: Terms page, polish, deploy, rehearse

```
TASK:
1. /terms: sections: platform role (marketplace, not a party to the contract) · 1% success fee on confirmed deals, paid by the buyer · refund/cancellation (fee refundable if cancelled before first dispatch) · user responsibilities (accurate documents, own testing, permits and pollution-control compliance) · no warranty on material quality · data sharing only with matched counterparties · prohibited listings · liability & disputes. Add the note "Template for prototype: requires legal review."
2. Run the plant manager test on every page (RULES §1); fix the top 5 confusions.
3. Deploy: backend + DB on Render/Railway (run the seed there), frontend on Vercel with NEXT_PUBLIC_API_URL pointing at the backend. Test from 4 different laptops on mobile hotspot AND venue Wi-Fi.
4. Record a full backup screen video of the demo.
✅ CHECK: the 4-laptop rehearsal works twice in a row without errors.
```

---

## 🎬 Demo script (4 laptops)

| Time | Laptop | Action |
|---|---|---|
| 0:00 | L1 Supplier (e.g. fac-12) | Log in → "Upload a by-product PDF" → drop a REAL fly ash SDS/test report → fields appear with evidence quotes → point at one quote: *"every value is traced to the document"* → Publish |
| 0:45 | L3 Buyer (fac-13) | 🔔 toast "New match found" appears **by itself** → open the card: Meets X of Y requirements, 22 km by road, ₹/t delivered, headroom |
| 1:15 | L3 | Click **I'm interested** |
| 1:25 | L1 | 🔔 Request → **Accept** → chat opens |
| 1:40 | L1 ↔ L3 | 2 quick messages → L1 sends an offer → L3 counters → L1 accepts |
| 2:30 | Both | 🎉 Deal page → show the **1% fee** line → "this is how we earn: only when the deal happens" |
| 2:50 | L2 / L4 | Map page: all facilities + matches, click → road route |
| 3:10 | — | Close: *"Upload a PDF, get matched, negotiate, close the deal. Every number is traceable or calculated, never invented."* |

---

## 🛡️ Verify-don't-trust prompts (use any time)

**After any phase**
```
Compare your last change with RULES.md and CODE.md. List every deviation, every function/package you used without verifying it exists, and every stub. Then run the tests and show the output. Report only; don't fix yet.
```
**When the AI says "done"**
```
Show the exact commands you ran and their output. Anything not run → mark it NOT VERIFIED.
```
**When it seems to invent things**
```
Stop. For each library/function in your last change, show where it is defined (file path or official docs link). Remove anything you can't point to.
```
**Bug fix**
```
Error: <paste>. Find the root cause first and explain it in 2–3 lines. Apply the smallest fix, re-run the failing step and show the output. Don't refactor unrelated code.
```
**Ease-of-use review**
```
Act as a 50-year-old plant manager using this page for the first time. List every moment of confusion (unclear words, too many fields, unclear next step, missing feedback). Then propose the minimal changes following RULES.md §1.
```
**Extraction audit**
```
For document_id <N>, show each extracted field next to the exact PDF line it came from, plus every dropped field with its reason. Confirm that no published value lacks verified evidence.
```
