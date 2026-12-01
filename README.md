# SymbioMatch

A web marketplace for industrial by-products: suppliers and buyers upload PDFs, the system extracts and verifies
the values, matches them, and they negotiate a deal. Specs: [RULES.md](RULES.md) (rules, also copied as
[CLAUDE.md](CLAUDE.md)), [CODE.md](CODE.md) (technical spec), [PROMPTS.md](PROMPTS.md) (build phases).

## Requirements

- Docker with Compose. On a Mac without Docker Desktop: `brew install colima docker-compose && colima start`.
  The `postgis/postgis` image is amd64-only, so Apple Silicon runs it via emulation (slower first start, works fine).
- Python 3.11+ and Node.js 20+.

## Run locally

```bash
# 1. Settings: copy, then change JWT_SECRET and SEED_PASSWORD
cp .env.example .env

# 2. Database (PostGIS on localhost:5432, db/user/pass = symbio)
docker compose up -d

# 3. Backend → http://localhost:8000  (tables are created on startup)
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
curl localhost:8000/api/health          # {"status":"ok"}

# 4. Seed the 15 facilities (needs backend/app/data/facilities.json, the team's GIS file)
.venv/bin/python -m app.data.seed                        # companies + one user each (username = fac-01 …)
.venv/bin/python -m app.data.seed --with-team-listings   # + listings/requirements labelled "Team input"

# 5. Frontend → http://localhost:3000
cd ../frontend
npm install
npm run dev
```

Seeded users log in with their facility code in lower case (`fac-08`) and the `SEED_PASSWORD` from `.env`.
A company can also **claim** its seeded facility on the sign-up page ("Use your facility code"), which sets its own
username and password.

## Tests and checks

```bash
cd backend && .venv/bin/python -m pytest -q   # uses a separate database "symbio_test" (created automatically)
cd backend && .venv/bin/ruff check app tests
cd frontend && npm run lint && npm run build
```

## Auth (Phase 2)

- `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, plus `POST /api/auth/logout`,
  `GET /api/auth/session` (public: `{user | null}`, used by the frontend so logged-out pages don't log a 401) and
  `GET /api/auth/belts` (public: seeded industrial belts for the sign-up location dropdown).
- The JWT (24 h) is stored in an **httpOnly cookie** set by the backend; JavaScript never sees it. API clients
  may also send `Authorization: Bearer <token>`.
- Deploying frontend and backend on **different domains** (Vercel + Render): set `FRONTEND_URL` to the frontend
  URL, `COOKIE_SAMESITE=none` and `COOKIE_SECURE=true` on the backend, and `NEXT_PUBLIC_API_URL` on the frontend.

## PDF extraction (Phase 3)

- `POST /api/uploads` (multipart `file` + `kind` = `supplier_sds` | `buyer_requirement`, ≤ 15 MB PDF) →
  text per page (PyMuPDF) → Gemini proposes fields with quotes → `services/verify.py` keeps only values whose quote
  is really in the PDF and whose number is inside the quote → draft stored on `documents.extraction`.
- `dropped_fields` lists only the field name and reason; a value that failed verification is never returned
  (the raw AI answer is kept in `ai_logs`).
- Scanned PDF (< 50 characters of text), no `LLM_API_KEY`, or an AI error → empty fields + a message to type
  the values in.
- To enable AI: in `.env` set `LLM_PROVIDER=gemini` and `LLM_API_KEY=<key from Google AI Studio>`
  (`LLM_MODEL` optional), then restart the backend.
- `GET /api/documents/{id}/file` streams the PDF to its owner (matched counterparties are added in Phase 7).

## Frontend notes

- MapLibre runs in the browser only (`next/dynamic` with `ssr: false`). Its worker file is copied to
  `frontend/public/` by `scripts/copy-maplibre-worker.mjs` (runs automatically on install/dev/build); import
  MapLibre via `@/lib/maplibre`, which sets the worker URL.
- `NEXT_PUBLIC_API_URL` defaults to `http://localhost:8000/api`; for a deploy, set it in the frontend environment.
