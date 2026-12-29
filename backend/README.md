# ClassCo Backend

FastAPI modular-monolith foundation for the independent ClassCo application.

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

The API is available at `http://localhost:8000`. Foundation endpoints are `/api/v1/health` and `/api/v1/ready`. Milestone 2 adds `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/logout`, `/api/v1/me`, and tenant settings endpoints.

## Scope

Milestone 2 contains identity, PostgreSQL-backed opaque sessions, Argon2id passwords, session-bound CSRF protection, membership-based tenant resolution, and tenant settings isolation. Email verification, password recovery, production gateway rate limiting, and all teacher-domain modules remain pending.

Authentication uses HttpOnly server-side session cookies. The CSRF cookie is readable by browser code and must be echoed in `X-CSRF-Token` for logout and tenant-settings mutations. Never move authentication tokens to localStorage or sessionStorage.
