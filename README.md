# FrostTrack Backend

FastAPI backend for the FrostTrack frozen foods & fish inventory management system.

## Stack

| Component | Technology |
|---|---|
| Runtime | Python 3.12 |
| Framework | FastAPI 0.115 |
| ORM | SQLAlchemy 2.x (async) |
| Driver | asyncpg |
| Migrations | Alembic |
| Auth | Supabase JWT (python-jose HS256) |
| Image processing | Pillow |
| Containerisation | Docker + docker-compose |

---

## Quick Start

### 1. Clone & install

```bash
cd backend

# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Install all dependencies (including dev)
pip install -e ".[dev]"
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env and fill in all required values (see below)
```

### 3. Run database migrations

```bash
alembic upgrade head
```

### 4. Start the development server

```bash
uvicorn app.main:app --reload --port 8000
```

The API is now available at `http://localhost:8000`.

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Health check: `http://localhost:8000/health`

---

## Required Environment Variables

Copy `.env.example` to `.env` and fill in the following:

| Variable | Description | Where to find it |
|---|---|---|
| `SUPABASE_URL` | Your Supabase project URL | Dashboard → Settings → API |
| `SUPABASE_ANON_KEY` | Supabase anonymous/public key | Dashboard → Settings → API |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service role key (secret) | Dashboard → Settings → API |
| `DATABASE_URL` | Async PostgreSQL connection string | `postgresql+asyncpg://user:pass@host:5432/dbname` |
| `JWT_SECRET` | Supabase JWT secret | Dashboard → Settings → API → JWT Secret |
| `ENVIRONMENT` | `development` or `production` | Set manually |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins | e.g. `http://localhost:3000` |

> **Note on DATABASE_URL:** The URL **must** use the `postgresql+asyncpg://` scheme.
> For Supabase, use the **Direct connection** string from Dashboard → Settings → Database,
> replacing `postgresql://` with `postgresql+asyncpg://`.

---

## Running with Docker

```bash
# Build and start
docker-compose up --build

# The API will be available at http://localhost:8000
```

---

## Running Migrations

```bash
# Apply all pending migrations
alembic upgrade head

# Check current revision
alembic current

# Generate a new migration (after changing models)
alembic revision --autogenerate -m "describe your change"

# Rollback one step
alembic downgrade -1
```

---

## Running Tests

```bash
pytest

# With coverage
pytest --cov=app --cov-report=term-missing
```

Tests use an in-memory SQLite database by default. To run against a real PostgreSQL database, set `TEST_DATABASE_URL` in your environment.

---

## Project Structure

```
backend/
├── app/
│   ├── main.py              # FastAPI app factory, CORS, health check
│   ├── core/
│   │   ├── config.py        # pydantic-settings configuration
│   │   └── auth.py          # JWT middleware + RBAC dependencies
│   ├── db/
│   │   ├── base.py          # Async engine, session factory, get_db()
│   │   └── models.py        # SQLAlchemy ORM models
│   └── routers/             # API route modules (added in 003-backend-api)
│       └── __init__.py
├── migrations/
│   ├── env.py               # Alembic async environment
│   ├── script.py.mako       # Migration file template
│   └── versions/
│       └── 001_initial.py   # Initial schema migration
├── tests/
│   ├── conftest.py          # Pytest fixtures
│   └── __init__.py
├── .env.example             # Environment variable template
├── alembic.ini              # Alembic configuration
├── docker-compose.yml       # Local dev container setup
├── Dockerfile               # Container image definition
└── pyproject.toml           # Python project + dependencies
```

---

## Authentication

All API endpoints (except `GET /health`) require a valid Supabase JWT in the `Authorization: Bearer <token>` header.

Tokens are obtained by the frontend via `supabase.auth.signInWithPassword()` and attached to every request via the Axios interceptor in `frontend/src/lib/api-client.ts`.

### Roles

| Role | Permissions |
|---|---|
| `admin` | Full access — all read/write/delete operations |
| `staff` | Create and update products, record sales and purchases |
| `viewer` | Read-only access to all data |

---

## API Base URL

All API routes are prefixed with `/api`. The frontend connects to:

```
http://localhost:8000/api   (development)
```

Configure this in the frontend via `NEXT_PUBLIC_API_BASE_URL`.

---

## Connecting to Frontend

### Required `frontend/.env.local` variables

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### Running both services locally

Terminal 1 — backend:
```bash
cd backend
source .venv/bin/activate   # Windows: .venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

Terminal 2 — frontend:
```bash
cd frontend
npm run dev
# Runs at http://localhost:3000
```

### CORS configuration

The backend allows `http://localhost:3000` by default (configured via `ALLOWED_ORIGINS` in `backend/.env`).
To add additional origins (e.g. a staging URL), set:

```env
ALLOWED_ORIGINS=http://localhost:3000,https://your-staging-domain.com
```

The value is comma-separated. `allow_credentials=True`, `allow_methods=["*"]`, and `allow_headers=["*"]` are set in `app/main.py`, so `Authorization` and `Content-Type` headers are accepted from the frontend.
