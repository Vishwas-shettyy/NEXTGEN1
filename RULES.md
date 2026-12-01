# RULES.md: SymbioMatch Engineering Rules (v2)

> Put this file in the repo root **and** copy it as `CLAUDE.md` (Claude Code) / `.cursorrules` (Cursor) / `AGENTS.md`.
> These rules override any prompt that conflicts with them.

---

## 0. What we are building

**SymbioMatch is a web-based B2B marketplace for industrial by-products.**

1. A **Supplier** company creates an account (company name + username + password) and **uploads a PDF** (SDS / test report) for each by-product.
2. A **Buyer** company creates an account and **uploads a PDF** of its material requirement (spec sheet).
3. The system **reads the PDFs**, extracts values (every value linked to the exact line it came from), and the user confirms them.
4. The system **matches** suppliers and buyers automatically: same material, spec check, road distance (OSRM), estimated delivered cost, buyer's max price.
5. The buyer sees **recommendations instantly**, clicks **"I'm interested"**, the supplier **accepts**, and they **chat and negotiate** with offer cards.
6. When both accept an offer, a **Deal** is confirmed and a **1% platform fee** (paid by the buyer) appears in the deal summary. No real payment in the prototype.
7. A **GIS map** shows all facilities and matches.

SymbioMatch **recommends potential opportunities**. It never certifies a material as safe or compatible, and the companies themselves verify and agree the deal.

### Build priority (do not skip ahead)
| Priority | Features |
|---|---|
| **P0: Core** | Accounts & roles · Supplier PDF upload → extraction → confirm · Buyer PDF upload → extraction → confirm · Auto-matching + recommendations · Interest → accept → chat → offers → deal + fee · GIS map |
| **P1: Next** | Terms & fee acceptance page · Notifications polish · Win-Win price bar in chat |
| **P2: Later** | FAQ · Help & support · AI chatbot · Landing page polish |

---

## 1. ⭐ EASE OF USE: the #1 rule (judges said this explicitly)

Every screen must pass the **"plant manager test"**: a busy 50-year-old plant manager who has never seen the app completes the task without help.

1. **One main action per screen**, as a big orange button. Secondary actions are small text links.
2. **Never ask for what we can extract.** The PDF fills the form; the user only checks and confirms.
3. **Max 3 steps per task**, with a visible progress bar: `① Upload → ② Check → ③ Publish`.
4. **Plain words, no jargon.** Say "Matches your needs 3 of 3", not "Spec compliance 100%". Say "Estimated cost delivered to you", not "Landed cost". Say "Interested buyers", not "Inbound leads".
5. **The home page tells the user what to do next**: "👉 Upload your first by-product PDF", "🔔 2 buyers are interested, reply now".
6. **Drag-and-drop upload** with a big drop zone, plus a "Choose file" button.
7. **Every status is a coloured badge with words**: `Waiting for supplier`, `Chat open`, `Offer sent`, `Deal confirmed ✅`.
8. **Every empty state helps**: "No matches yet. We'll show buyers here as soon as one needs your material."
9. **Instant feedback**: a toast after every action ("Published ✓", "Request sent ✓").
10. **Forgiving**: everything confirmed can be edited later; destructive actions ask "Are you sure?".
11. **Readable**: body text ≥ 15px, buttons ≥ 44px tall, high contrast, works on laptop first and mobile second.
12. **Numbers are formatted for India**: ₹1,20,000, "t/month", "km".
13. **Tooltips (ⓘ)** explain any number: "Estimated delivered cost = price + distance × freight rate".
14. **No dead ends**: every page has a clear way back to the dashboard.

---

## 2. Anti-hallucination rules for AI coding assistants (YOU, the agent)

1. **Never invent APIs, packages, functions, env vars or file paths.** If unsure, check (`package.json`, `requirements.txt`, the docs, the existing code) or ask.
2. **Read before you write.** Open a file before editing it; find a function's definition before calling it.
3. **No "done" without proof.** Show test output, a curl response or build output. If you could not run it, write **NOT VERIFIED**.
4. **No silent placeholders.** No `TODO`, `...`, fake returns, or hard-coded demo responses pretending to be real logic. If a stub is unavoidable: `// STUB: <reason>`, listed in the summary.
5. **Stay in scope and in the stack** (§4). No new frameworks or services without asking.
6. **Small diffs**: one feature per change; don't reformat unrelated files.
7. **Ambiguity → ask one question.** If you must assume, write `ASSUMPTION:` in the summary.
8. **Pin versions** of everything you install.
9. **End every task with:**
   ```
   ## Summary
   - Changed files:
   - How I verified (commands + key output):
   - Not verified / stubs:
   - Assumptions:
   - Next step:
   ```

---

## 3. Anti-hallucination rules for the PRODUCT's AI (runtime)

The LLM is used for ONE job in P0: **reading PDFs into structured fields.** It is never a decision-maker.

| Rule | Enforcement in code |
|---|---|
| **Evidence or nothing** | Every extracted value must include `evidence`: an exact quote from the PDF text. |
| **Evidence is verified by code** | Backend checks that the evidence quote really exists in the extracted PDF text (normalized whitespace/case), and that the value's number appears inside the quote. If not → the field is dropped and shown as "Not found in document". |
| **Closed-set material** | `material_id` must be one of the IDs in `materials_reference.json`, or `"unknown"`. Anything else is rejected. |
| **Schema-validated** | LLM output is parsed with Pydantic. Invalid → retry once → else return only what passed validation. |
| **Never guess numbers** | Price, quantity, location, distance and cost NEVER come from the LLM unless they are evidenced in the PDF. Distance comes from OSRM; cost from the formula. |
| **Missing = missing** | If not in the PDF → `null` → UI shows "Not in document: please enter" (user types it). |
| **No safety verdicts** | No "safe", "compatible", "approved", "certified" anywhere in AI output or UI. Use "Matches your stated requirements based on the supplier's document". |
| **Human confirms** | Nothing extracted is published until the user clicks Confirm on the review screen. |
| **Show the source** | The review screen shows each value next to its highlighted evidence quote. |
| **temperature = 0** | For all extraction calls. |
| **Logged** | Every LLM call is stored in `ai_logs` (prompt, response, valid, dropped fields). |
| **Works without AI** | If the LLM key is missing or the call fails, the user can fill the form manually. The app never breaks. |

Matching, scoring, routing, cost and fees are **100% deterministic code**. No LLM.

---

## 4. Fixed stack

| Layer | Tech |
|---|---|
| Frontend | Next.js (App Router) + TypeScript (strict) + Tailwind CSS |
| Map | MapLibre GL JS + OpenStreetMap tiles (attribution always visible) |
| Backend | Python 3.11+ + FastAPI + Pydantic v2 + SQLAlchemy 2 |
| Auth | Username + password: bcrypt (passlib) hashing + JWT (httpOnly cookie or Bearer token). **No Google/Gmail login.** |
| DB | PostgreSQL 15+ with PostGIS (Docker locally; hosted Postgres with PostGIS for the demo, e.g. Supabase/Neon used only as a database) |
| PDF text | PyMuPDF (`fitz`) or pdfplumber |
| AI | One hosted LLM API behind `services/llm_client.py` (provider via env) |
| Routing | OSRM HTTP API |
| Live updates | Polling every 3 s (`/api/me/inbox`). No WebSockets in P0. |
| File storage | Uploaded PDFs saved on the backend disk (`/uploads/<uuid>.pdf`) or object storage; path in DB |
| Deploy | Frontend → Vercel; backend + DB → Render/Railway (one public URL so all 4 laptops share the same data) |

---

## 5. Data honesty rules

1. Real company **names and locations** come from our compiled facilities file. Prices, quantities and CO₂ figures we entered are labelled **"Team input: not confirmed by the company"** wherever shown.
2. Uploaded PDFs are real documents. The UI shows the file name and "Values extracted from this document".
3. Every cost shown says **"Estimated"**. The freight rate is shown and editable.
4. Every recommendation shows: **"Potential match: both companies must verify the material and terms."**
5. The deal fee shows: **"Platform fee 1% (prototype: no payment processed)."**
6. If OSRM fails → straight-line × 1.3, labelled **"Approximate distance"**.

---

## 6. Code quality

- TypeScript strict; no `any` without a comment. Python type hints; `ruff` clean.
- All request/response bodies are Pydantic models; `frontend/types/api.ts` mirrors them.
- Errors: `{ "error": { "code", "message" } }`; the UI shows friendly text, never stack traces.
- Auth on every non-public endpoint; users only see their own uploads, requests and chats.
- Secrets only in `.env`; provide `.env.example`.
- Each core service (extract-verify, match, route, cost, fee) has ≥ 2 unit tests incl. an edge case.
- Small commits: `feat:`, `fix:`, `chore:`.

## 7. Brand

Navy `#0B3A75` · Orange `#F37021` (primary buttons) · Blue `#1F6FEB` (suppliers) · Teal `#1597A8` · Green `#2E9E5B` (success) · Red `#D64545` (errors) · Background `#F4F8FD`. Font: Inter / system sans.

## 8. Definition of Done

- [ ] Works end-to-end in the browser with two accounts on two different laptops (or two browsers)
- [ ] Passes the plant manager test (§1)
- [ ] Typed API + validation + auth
- [ ] Tests pass
- [ ] Honesty labels present (§5)
- [ ] No console errors
- [ ] Summary block written
