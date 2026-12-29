# Classco Deployment and Operations

## Environments

Development, test, staging, and production use separate credentials and databases. Production configuration is validated at startup and refuses unsafe missing secrets.

## Services

V1 backend services are the FastAPI application and PostgreSQL. A database-backed outbox worker is introduced with messaging. Redis, Celery, and other infrastructure are not required for the foundation.

## Database operations

Migrations are reviewed and run forward-only in deployment. Destructive migrations require explicit approval and backup verification. Database readiness checks validate connectivity without exposing credentials.

## Observability

Use structured logs with request and job correlation IDs. Metrics include request latency/errors, database readiness, outbox age, worker failures, SMS outcomes, payment failures, forecast age, and backup/restore results. Logs redact secrets and sensitive payloads.

## Reliability

Workers use leases, bounded exponential backoff with jitter, maximum attempts, dead-letter state, graceful shutdown, and idempotency. Provider outages must not lose committed outbox intent.

## Recovery

Document backup schedule, retention, recovery point objective, recovery time objective, restore procedure, migration rollback limitations, and periodic restore drills. Exact retention and RPO/RTO values require product-owner and operational approval.

## Local workflow

The backend is run from `backend/` with a managed Python environment, PostgreSQL from Docker Compose, Alembic for migrations, pytest for tests, Ruff for lint/format, and mypy for static checks.
