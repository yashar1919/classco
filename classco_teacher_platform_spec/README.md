# Classco --- Teacher-First Private Teaching Platform

## Documentation package / Product and engineering baseline

**Status:** Proposed consolidated baseline for review and implementation
planning\
**Version:** 1.0\
**Scope:** V1 is private one-to-one teaching only. The domain model must
preserve a clean extension path to group classes, but group-class
workflows are not part of V1.

## What this package defines

1.  `PRODUCT_REQUIREMENTS.md` --- product scope, users, workflows,
    features and acceptance criteria.
2.  `BUSINESS_RULES.md` --- authoritative rules for schedules, sessions,
    pricing, cancellations, balances, packages, monthly tuition and
    forecasts.
3.  `DOMAIN_MODEL.md` --- domain concepts, relationships, invariants and
    lifecycle boundaries.
4.  `DATABASE_SPECIFICATION.md` --- PostgreSQL entities, constraints,
    indexes, snapshots and transaction rules.
5.  `BACKEND_ARCHITECTURE.md` --- FastAPI modular-monolith structure,
    service boundaries, API conventions and security.
6.  `FRONTEND_ARCHITECTURE.md` --- Next.js application structure,
    navigation, interaction patterns and UX requirements.
7.  `MESSAGING_AND_AUTOMATION.md` --- SMS templates, triggers,
    scheduling, retries, idempotency and delivery status.
8.  `IMPLEMENTATION_ROADMAP.md` --- phased delivery sequence, task
    boundaries, Definition of Done and AI-agent operating instructions.
9.  `TESTING_STRATEGY.md` --- domain, integration, security, concurrency
    and end-to-end test scenarios.

## Product principles

- The teacher controls the working method. The software organizes,
  calculates, forecasts and reminds; it must not force a single
  tuition or cancellation policy.
- Pricing dimensions are independent and composable. Hourly,
  per-session, monthly, package, custom and manual session pricing
  must coexist without one mode disabling the others.
- Session status, attendance, delivered duration, charge decision and
  payment are separate facts.
- Historical records must not silently change when a schedule, price,
  policy or student profile is edited.
- Money is stored as integer Rial. Toman is a display/input
  denomination only, with explicit conversion.
- Calendar dates are stored as real dates/timestamps; Persian calendar
  is a presentation/input layer.
- All teacher-owned records are tenant-scoped. The authenticated
  identity determines the tenant; client-supplied teacher IDs are
  never authorization.
- Financial records are append-only. Corrections are represented by
  reversals or adjustment entries, not destructive edits.
- V1 supports one active student per private class. The enrollment
  relation is still modeled explicitly to enable future group classes.
- Do not build group-class UI or group billing in V1.

## Project independence

ClassCo is a completely new and independent application. This package
is the only project source of truth. It does not depend on, migrate from,
or preserve compatibility with any earlier application, repository,
database, worktree or deployment.

The target implementation is a FastAPI modular monolith with PostgreSQL,
SQLAlchemy 2.x, Pydantic v2, and a versioned `/api/v1` contract. The
frontend will be implemented later against that documented contract.

## How to use with an AI coding agent

1.  Give the agent this complete package, not just one file.
2.  Ask it to read every document before proposing code.
3.  Require it to list conflicts, ambiguities and implementation
    dependencies first.
4.  Require a traceability matrix mapping every requirement to a domain
    rule, database constraint, API and test.
5.  Implement in the order in `IMPLEMENTATION_ROADMAP.md`.
6.  Work feature-by-feature. Never ask the agent to generate the entire
    backend or frontend in one task.
7.  Require tests and a reviewed migration for every persisted domain
    change.
8.  The agent must stop and ask before changing a canonical business
    rule or deleting historical data.

## Important scope clarification

This is a product and technical specification package, not a claim that
code has been implemented, tested or deployed. Exact SMS provider,
hosting, payment gateway and operational retention choices must be
confirmed during the relevant phase. The system should isolate these
providers behind adapters.
