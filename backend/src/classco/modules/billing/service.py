import hashlib
import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from classco.core.errors import AppError
from classco.modules.billing.models import (
    AuditEvent,
    Charge,
    ChargeCalculationSnapshot,
    ChargeSuggestion,
)
from classco.modules.billing.schemas import ChargeSuggestionCreate
from classco.modules.identity.models import Membership, Tenant, UserAccount, utc_now
from classco.modules.pricing.calculator import SessionFacts
from classco.modules.pricing.service import get_version_snapshot, preview
from classco.modules.scheduling.models import ScheduledOccurrence

Identity = tuple[UserAccount, Tenant, Membership]


def _date_value(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _request_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


async def _occurrence_facts(
    session: AsyncSession, tenant_id: UUID, occurrence_id: UUID
) -> tuple[SessionFacts, dict[str, Any]]:
    occurrence = await session.scalar(
        select(ScheduledOccurrence).where(
            ScheduledOccurrence.tenant_id == tenant_id,
            ScheduledOccurrence.id == occurrence_id,
        )
    )
    if occurrence is None:
        raise AppError("RESOURCE_NOT_FOUND", "The occurrence was not found.", 404)
    if occurrence.status not in {"scheduled", "rescheduled", "cancelled"}:
        raise AppError("INVALID_LIFECYCLE", "The occurrence cannot be charged.", 409)
    effective_occurrence = occurrence
    visited = {occurrence.id}
    while effective_occurrence.status == "rescheduled":
        replacements = list(
            await session.scalars(
                select(ScheduledOccurrence).where(
                    ScheduledOccurrence.tenant_id == tenant_id,
                    ScheduledOccurrence.source_occurrence_id == effective_occurrence.id,
                )
            )
        )
        if len(replacements) != 1:
            raise AppError(
                "INVALID_OCCURRENCE_CHAIN",
                "The occurrence replacement chain is missing or ambiguous.",
                409,
            )
        replacement = replacements[0]
        if replacement.id in visited:
            raise AppError(
                "INVALID_OCCURRENCE_CHAIN",
                "The occurrence replacement chain contains a cycle.",
                409,
            )
        visited.add(replacement.id)
        effective_occurrence = replacement
    local_occurrence_date = effective_occurrence.local_occurrence_date
    occurrence_timezone = effective_occurrence.timezone
    if local_occurrence_date is None or not occurrence_timezone:
        raise AppError(
            "INVALID_OCCURRENCE_DATA",
            "The occurrence is missing local date or timezone data.",
            409,
        )
    try:
        zone = ZoneInfo(occurrence_timezone)
    except ZoneInfoNotFoundError as exc:
        raise AppError(
            "INVALID_OCCURRENCE_DATA",
            "The occurrence timezone is invalid.",
            409,
        ) from exc
    planned_start = effective_occurrence.planned_start_at
    if (
        planned_start.tzinfo is None
        or planned_start.astimezone(zone).date() != local_occurrence_date
    ):
        raise AppError(
            "INVALID_OCCURRENCE_DATA",
            "The occurrence local date and timezone do not match its planned start.",
            409,
        )
    planned_minutes = int(
        (
            effective_occurrence.planned_end_at - effective_occurrence.planned_start_at
        ).total_seconds()
        / 60
    )
    outcome: Literal["cancelled", "scheduled"] = (
        "cancelled" if effective_occurrence.status == "cancelled" else "scheduled"
    )
    facts = SessionFacts(
        planned_minutes=planned_minutes,
        outcome=outcome,
        calculation_date=local_occurrence_date,
    )
    persisted = {
        "requested_occurrence_id": str(occurrence.id),
        "effective_occurrence_id": str(effective_occurrence.id),
        "status": effective_occurrence.status,
        "planned_start_at": effective_occurrence.planned_start_at.isoformat(),
        "planned_end_at": effective_occurrence.planned_end_at.isoformat(),
        "planned_minutes": planned_minutes,
        "source_type": occurrence.source_type,
        "local_occurrence_date": local_occurrence_date.isoformat(),
        "timezone": occurrence_timezone,
    }
    return facts, persisted


def _snapshot_payload(
    snapshot: Any,
    result: Any,
    facts: SessionFacts,
    occurrence_facts: dict[str, Any] | None,
) -> dict[str, Any]:
    applied_discounts = {discount.discount_id: discount for discount in result.discounts}
    return {
        "pricing_version_id": snapshot.version_id,
        "pricing_version_number": snapshot.version_number,
        "pricing_plan_id": snapshot.plan_id,
        "currency": result.currency,
        "calculator_version": result.calculator_version,
        "session_facts": {
            "planned_minutes": facts.planned_minutes,
            "delivered_minutes": facts.delivered_minutes,
            "billable_minutes": facts.billable_minutes,
            "outcome": facts.outcome,
            "billing_event": facts.billing_event,
            "calculation_date": _date_value(facts.calculation_date),
            "pricing_plan_id": facts.pricing_plan_id,
            "occurrence_id": facts.occurrence_id,
            "billing_period_start": _date_value(facts.billing_period_start),
            "billing_period_end": _date_value(facts.billing_period_end),
        },
        "occurrence_facts": occurrence_facts,
        "components": [
            {
                "id": component.id,
                "name": component.name,
                "model": component.model,
                "amount_rial": component.amount_rial,
                "rate_per_minute_rial": (
                    None
                    if component.rate_per_minute_rial is None
                    else str(component.rate_per_minute_rial)
                ),
                "included_minutes": component.included_minutes,
                "included_sessions": component.included_sessions,
                "adds_charge": component.adds_charge,
                "consumes_entitlement": component.consumes_entitlement,
                "informational_only": component.informational_only,
                "custom_lines": [
                    {
                        "description": line.description,
                        "quantity": str(line.quantity),
                        "unit_rate_rial": str(line.unit_rate_rial),
                        "amount_rial": int(
                            (line.quantity * line.unit_rate_rial).quantize(
                                Decimal("1"), rounding=ROUND_HALF_UP
                            )
                        ),
                    }
                    for line in component.custom_lines
                ],
            }
            for component in snapshot.components
        ],
        "lines": [
            {
                "component_id": line.component_id,
                "description": line.description,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "unit_rate_rial": str(line.unit_rate_rial),
                "amount_rial": line.amount_rial,
            }
            for line in result.lines
        ],
        "discounts": [
            {
                "discount_id": configured.id,
                "description": configured.name,
                "discount_type": configured.discount_type,
                "value": str(configured.value),
                "stacking": configured.stacking,
                "scope": configured.scope,
                "target_plan_id": configured.target_plan_id,
                "target_period_start": _date_value(configured.target_period_start),
                "target_period_end": _date_value(configured.target_period_end),
                "target_occurrence_id": configured.target_occurrence_id,
                "target_component_id": configured.target_component_id,
                "valid_from": _date_value(configured.valid_from),
                "valid_until": _date_value(configured.valid_until),
                "amount_rial": (
                    None if discount is None else discount.amount_rial
                ),
            }
            for configured in snapshot.discounts
            for discount in [applied_discounts.get(configured.id)]
        ],
        "subtotal_rial": result.subtotal_rial,
        "total_rial": result.total_rial,
        "rounding": result.rounding,
        "warnings": list(result.warnings),
        "requires_approval": result.requires_approval,
    }


async def create_suggestion(
    session: AsyncSession,
    identity: Identity,
    payload: ChargeSuggestionCreate,
    idempotency_key: str,
    request_id: str | None = None,
) -> ChargeSuggestion:
    user, tenant, _ = identity
    request_hash = _request_hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(ChargeSuggestion).where(
            ChargeSuggestion.tenant_id == tenant.id,
            ChargeSuggestion.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    occurrence_facts: dict[str, Any] | None = None
    if payload.occurrence_id is not None:
        facts, occurrence_facts = await _occurrence_facts(
            session, tenant.id, payload.occurrence_id
        )
    else:
        if payload.planned_minutes is None:
            raise AppError(
                "VALIDATION_ERROR", "planned_minutes is required without occurrence_id"
            )
        facts = SessionFacts(
            planned_minutes=payload.planned_minutes,
            delivered_minutes=payload.delivered_minutes,
            billable_minutes=payload.billable_minutes,
            outcome=payload.outcome,  # type: ignore[arg-type]
            billing_event=payload.billing_event,  # type: ignore[arg-type]
            calculation_date=payload.calculation_date,
            billing_period_start=payload.billing_period_start,
            billing_period_end=payload.billing_period_end,
        )
    pricing_snapshot = await get_version_snapshot(session, tenant.id, payload.version_id)
    facts = replace(
        facts,
        calculation_date=(
            date.fromisoformat(occurrence_facts["local_occurrence_date"])
            if occurrence_facts is not None
            else facts.calculation_date
        ),
        pricing_plan_id=pricing_snapshot.plan_id,
        occurrence_id=(
            None if occurrence_facts is None else occurrence_facts["effective_occurrence_id"]
        ),
    )
    result = await preview(session, tenant.id, payload.version_id, facts)
    if occurrence_facts is not None and facts.delivered_minutes is None:
        result = replace(
            result,
            requires_approval=True,
            warnings=(*result.warnings, "Actual delivered duration is unavailable."),
        )
    snapshot = ChargeCalculationSnapshot(
        tenant_id=tenant.id,
        amount_rial=result.total_rial,
        currency=result.currency,
        snapshot_json=_snapshot_payload(pricing_snapshot, result, facts, occurrence_facts),
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    session.add(snapshot)
    await session.flush()
    suggestion = ChargeSuggestion(
        tenant_id=tenant.id,
        pricing_version_id=payload.version_id,
        snapshot_id=snapshot.id,
        student_id=payload.student_id,
        class_id=payload.class_id,
        enrollment_id=payload.enrollment_id,
        occurrence_id=payload.occurrence_id,
        amount_rial=result.total_rial,
        currency=result.currency,
        status="suggested",
        requires_approval=result.requires_approval,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        created_by_user_id=user.id,
        created_at=utc_now(),
    )
    session.add(suggestion)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        existing = await session.scalar(
            select(ChargeSuggestion).where(
                ChargeSuggestion.tenant_id == tenant.id,
                ChargeSuggestion.idempotency_key == idempotency_key,
            )
        )
        if existing is None:
            raise
        if existing.request_hash != request_hash:
            raise AppError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409
            ) from exc
        return existing
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="pricing.suggestion_created",
            entity_type="charge_suggestion",
            entity_id=suggestion.id,
            after_json={"amount_rial": result.total_rial, "status": "suggested"},
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return suggestion


async def approve_suggestion(
    session: AsyncSession,
    identity: Identity,
    suggestion_id: UUID,
    idempotency_key: str,
    reason: str | None,
    request_id: str | None = None,
) -> Charge:
    user, tenant, _ = identity
    request_hash = _request_hash({"suggestion_id": str(suggestion_id), "reason": reason})
    existing = await session.scalar(
        select(Charge).where(
            Charge.tenant_id == tenant.id,
            Charge.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.suggestion_id != suggestion_id or existing.request_hash != request_hash:
            raise AppError("IDEMPOTENCY_CONFLICT", "The idempotency key was already used.", 409)
        return existing
    suggestion = await session.scalar(
        select(ChargeSuggestion)
        .where(ChargeSuggestion.tenant_id == tenant.id, ChargeSuggestion.id == suggestion_id)
        .with_for_update()
    )
    if suggestion is None:
        raise AppError("CHARGE_SUGGESTION_NOT_FOUND", "Charge suggestion not found.", 404)
    if suggestion.status == "approved":
        charge = await session.scalar(
            select(Charge).where(
                Charge.tenant_id == tenant.id, Charge.suggestion_id == suggestion.id
            )
        )
        if charge is not None:
            return charge
    if suggestion.status == "invalidated":
        raise AppError("CHARGE_SUGGESTION_STALE", "The suggestion must be recalculated.", 409)
    if suggestion.status != "suggested":
        raise AppError("INVALID_CHARGE_STATE", "Only suggested charges can be approved.")
    occurrence_id = suggestion.occurrence_id
    if occurrence_id is not None:
        _, current_occurrence = await _occurrence_facts(session, tenant.id, occurrence_id)
        original_snapshot = await session.get(ChargeCalculationSnapshot, suggestion.snapshot_id)
        if original_snapshot is None:
            raise AppError("CHARGE_SNAPSHOT_NOT_FOUND", "Charge snapshot not found.", 409)
        original_occurrence = original_snapshot.snapshot_json.get("occurrence_facts")
        if current_occurrence != original_occurrence:
            suggestion.status = "invalidated"
            suggestion.invalidated_at = datetime.now(UTC)
            suggestion.invalidation_reason = "Occurrence facts changed after suggestion creation"
            session.add(
                AuditEvent(
                    tenant_id=tenant.id,
                    actor_user_id=user.id,
                    action="pricing.suggestion_invalidated",
                    entity_type="charge_suggestion",
                    entity_id=suggestion.id,
                    reason=suggestion.invalidation_reason,
                    request_id=request_id,
                    created_at=utc_now(),
                )
            )
            await session.flush()
            raise AppError("CHARGE_SUGGESTION_STALE", "The suggestion must be recalculated.", 409)
    charge = Charge(
        tenant_id=tenant.id,
        suggestion_id=suggestion.id,
        snapshot_id=suggestion.snapshot_id,
        amount_rial=suggestion.amount_rial,
        currency=suggestion.currency,
        status="approved",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        approved_by_user_id=user.id,
        approval_reason=reason,
        approved_at=utc_now(),
    )
    session.add(charge)
    suggestion.status = "approved"
    await session.flush()
    session.add(
        AuditEvent(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            action="charge.approved",
            entity_type="charge",
            entity_id=charge.id,
            reason=reason,
            after_json={"amount_rial": charge.amount_rial, "status": "approved"},
            request_id=request_id,
            created_at=utc_now(),
        )
    )
    return charge
