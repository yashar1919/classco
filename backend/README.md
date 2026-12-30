# Classco Backend

FastAPI modular-monolith foundation for the independent Classco application.

## Requirements

- Python 3.12
- Docker and Docker Compose for PostgreSQL
- `pip` and `venv`

`uv` was preferred by the project brief but is not installed in the current environment. The project therefore uses a standard virtual environment and `pip` without changing the dependency model.

## Local setup

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Start PostgreSQL and the backend from the repository root:

```powershell
docker compose up --build postgres backend
```

Or run the API locally after PostgreSQL is available:

```powershell
cd backend
$env:PYTHONPATH = "src"
python -m uvicorn classco.main:app --reload
```

## Checks

```powershell
cd backend
$env:PYTHONPATH = "src"
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy src
alembic check
```

The API is available at `http://localhost:8000`. Foundation endpoints are `/api/v1/health` and `/api/v1/ready`. Milestone 2 adds identity and tenant settings endpoints; Milestone 3 adds tenant-scoped `/api/v1/students`, `/api/v1/classes`, and explicit class enrollment endpoints.

Finance migrations are forward-only. In particular, migrations `20261230_14`
and `20261230_15` refuse downgrade because removing refund history or restoring
an earlier journal uniqueness or refund-cap rule could make the ledger
inconsistent.

## Scope

Milestone 2 contains identity, PostgreSQL-backed opaque sessions, Argon2id passwords, session-bound CSRF protection, membership-based tenant resolution, and tenant settings isolation. Milestone 3 contains student/class CRUD, archival, pagination/filtering, and explicit private-class enrollments. Scheduling, sessions, attendance, pricing, billing, finance, packages, messaging, reports, email verification, password recovery, and production gateway rate limiting remain pending.

Authentication uses HttpOnly server-side session cookies. The CSRF cookie is readable by browser code and must be echoed in `X-CSRF-Token` for logout and tenant-settings mutations. Never move authentication tokens to localStorage or sessionStorage.
