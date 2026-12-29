from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StudentCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    alternate_contact: str | None = Field(default=None, max_length=160)
    guardian_contact: str | None = Field(default=None, max_length=160)
    date_of_birth: date | None = None
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("full_name", "phone", "alternate_contact", "guardian_contact", "notes")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values if value.strip()]
        if len(set(normalized)) != len(normalized):
            raise ValueError("tags must be unique")
        if any(len(value) > 64 for value in normalized):
            raise ValueError("tag is too long")
        return normalized


class StudentUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    alternate_contact: str | None = Field(default=None, max_length=160)
    guardian_contact: str | None = Field(default=None, max_length=160)
    date_of_birth: date | None = None
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] | None = Field(default=None, max_length=20)
    status: str | None = Field(default=None, pattern="^(active|paused|archived)$")

    @field_validator("full_name", "phone", "alternate_contact", "guardian_contact", "notes")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        normalized = [value.strip() for value in values if value.strip()]
        if len(set(normalized)) != len(normalized):
            raise ValueError("tags must be unique")
        if any(len(value) > 64 for value in normalized):
            raise ValueError("tag is too long")
        return normalized


class StudentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    full_name: str
    phone: str | None
    alternate_contact: str | None
    guardian_contact: str | None
    date_of_birth: date | None
    notes: str | None
    tags: list[str]
    status: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StudentPage(BaseModel):
    items: list[StudentResponse]
    total: int
    limit: int
    offset: int


class ClassCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    subject: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=240)
    mode: str | None = Field(default=None, max_length=32)
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("title", "subject", "description", "location", "mode")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_dates(self) -> "ClassCreate":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class ClassUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    subject: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=240)
    mode: str | None = Field(default=None, max_length=32)
    start_date: date | None = None
    end_date: date | None = None
    status: str | None = Field(default=None, pattern="^(active|paused|completed|archived)$")

    @field_validator("title", "subject", "description", "location", "mode")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_dates(self) -> "ClassUpdate":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class ClassResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    title: str
    subject: str | None
    description: str | None
    location: str | None
    mode: str | None
    status: str
    class_type: str
    start_date: date | None
    end_date: date | None
    created_at: datetime
    updated_at: datetime


class ClassPage(BaseModel):
    items: list[ClassResponse]
    total: int
    limit: int
    offset: int


class EnrollmentCreate(BaseModel):
    student_id: UUID
    started_on: date | None = None


class EnrollmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    class_id: UUID
    student_id: UUID
    status: str
    started_on: date | None
    ended_on: date | None
    created_at: datetime
    updated_at: datetime


class EnrollmentPage(BaseModel):
    items: list[EnrollmentResponse]
    total: int
    limit: int
    offset: int
