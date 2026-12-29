from datetime import date, datetime, time
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as error:
        raise ValueError("timezone must be a valid IANA timezone") from error
    return value


def _validate_window(start: time, duration: int | None, end: time | None) -> int:
    if (duration is None) == (end is None):
        raise ValueError("provide exactly one of duration_minutes or local_end_time")
    if end is not None:
        start_minutes = start.hour * 60 + start.minute
        end_minutes = end.hour * 60 + end.minute
        if end_minutes <= start_minutes:
            raise ValueError("local_end_time must be after local_start_time on the same day")
        duration = end_minutes - start_minutes
    if duration is None or duration <= 0 or duration >= 1440:
        raise ValueError("duration_minutes must be between 1 and 1439")
    start_minutes = start.hour * 60 + start.minute
    if start_minutes + duration >= 1440:
        raise ValueError("overnight sessions are not supported")
    return duration


class ScheduleSlotInput(BaseModel):
    weekday: int = Field(ge=1, le=7)
    local_start_time: time
    duration_minutes: int | None = Field(default=None, ge=1, le=1439)
    local_end_time: time | None = None
    timezone: str = Field(min_length=1, max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_timezone_name(cls, value: str) -> str:
        return validate_timezone(value)

    @model_validator(mode="after")
    def validate_window(self) -> "ScheduleSlotInput":
        self.duration_minutes = _validate_window(
            self.local_start_time, self.duration_minutes, self.local_end_time
        )
        return self


class ScheduleCreate(BaseModel):
    class_id: UUID
    effective_from: date
    effective_until: date | None = None
    slots: list[ScheduleSlotInput] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_dates_and_slots(self) -> "ScheduleCreate":
        if self.effective_until is not None and self.effective_until <= self.effective_from:
            raise ValueError("effective_until must be after effective_from")
        identities = [(slot.weekday, slot.local_start_time, slot.timezone) for slot in self.slots]
        if len(set(identities)) != len(identities):
            raise ValueError("schedule slots must have unique weekday and local start time")
        return self


class ScheduleVersionCreate(BaseModel):
    effective_from: date
    effective_until: date | None = None
    slots: list[ScheduleSlotInput] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def validate_dates_and_slots(self) -> "ScheduleVersionCreate":
        if self.effective_until is not None and self.effective_until <= self.effective_from:
            raise ValueError("effective_until must be after effective_from")
        identities = [(slot.weekday, slot.local_start_time, slot.timezone) for slot in self.slots]
        if len(set(identities)) != len(identities):
            raise ValueError("schedule slots must have unique weekday and local start time")
        return self


class ScheduleStatusUpdate(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class GenerateOccurrencesRequest(BaseModel):
    from_date: date
    to_date: date
    confirm_conflict: bool = False

    @model_validator(mode="after")
    def validate_range(self) -> "GenerateOccurrencesRequest":
        if self.to_date < self.from_date:
            raise ValueError("to_date must be on or after from_date")
        if (self.to_date - self.from_date).days > 366:
            raise ValueError("generation window cannot exceed 367 days")
        return self


class OneOffOccurrenceCreate(BaseModel):
    class_id: UUID
    local_date: date
    local_start_time: time
    duration_minutes: int | None = Field(default=None, ge=1, le=1439)
    local_end_time: time | None = None
    timezone: str = Field(min_length=1, max_length=64)
    confirm_conflict: bool = False
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("timezone")
    @classmethod
    def validate_timezone_name(cls, value: str) -> str:
        return validate_timezone(value)

    @model_validator(mode="after")
    def validate_window(self) -> "OneOffOccurrenceCreate":
        self.duration_minutes = _validate_window(
            self.local_start_time, self.duration_minutes, self.local_end_time
        )
        return self


class RescheduleOccurrenceRequest(BaseModel):
    local_date: date
    local_start_time: time
    duration_minutes: int | None = Field(default=None, ge=1, le=1439)
    local_end_time: time | None = None
    timezone: str = Field(min_length=1, max_length=64)
    confirm_conflict: bool = False
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("timezone")
    @classmethod
    def validate_timezone_name(cls, value: str) -> str:
        return validate_timezone(value)

    @model_validator(mode="after")
    def validate_window(self) -> "RescheduleOccurrenceRequest":
        self.duration_minutes = _validate_window(
            self.local_start_time, self.duration_minutes, self.local_end_time
        )
        return self


class DurationChangeRequest(BaseModel):
    duration_minutes: int = Field(ge=1, le=1439)
    confirm_conflict: bool = False
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_duration(self) -> "DurationChangeRequest":
        self.duration_minutes = _validate_window(time(0, 0), self.duration_minutes, None)
        return self


class OccurrenceActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ScheduleSlotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    weekday: int
    local_start_time: time
    duration_minutes: int
    timezone: str


class ScheduleVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_number: int
    effective_from: date
    effective_until: date | None
    slots: list[ScheduleSlotResponse]
    created_at: datetime


class ScheduleResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    class_id: UUID
    status: str
    versions: list[ScheduleVersionResponse]
    created_at: datetime
    updated_at: datetime


class SchedulePage(BaseModel):
    items: list[ScheduleResponse]
    total: int
    limit: int
    offset: int


class OccurrenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    class_id: UUID
    schedule_version_id: UUID | None
    schedule_slot_id: UUID | None
    source_occurrence_id: UUID | None
    source_type: str
    local_occurrence_date: date | None
    recurrence_sequence: int | None
    configured_local_start_time: time | None
    resolved_local_start_time: time | None
    timezone: str
    timezone_resolution: dict[str, Any]
    planned_start_at: datetime
    planned_end_at: datetime
    original_planned_start_at: datetime
    original_planned_end_at: datetime
    status: str
    created_at: datetime
    updated_at: datetime


class OccurrencePage(BaseModel):
    items: list[OccurrenceResponse]
    total: int
    limit: int
    offset: int


class GenerateOccurrencesResponse(BaseModel):
    items: list[OccurrenceResponse]
    generated: int
    existing: int


class ConflictResponse(BaseModel):
    occurrence_id: UUID
    resource_type: str
    class_id: UUID
    planned_start_at: datetime
    planned_end_at: datetime
    status: str


class ExceptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    occurrence_id: UUID
    replacement_occurrence_id: UUID | None
    exception_type: str
    reason: str | None
    original_planned_start_at: datetime
    original_planned_end_at: datetime
    created_at: datetime
