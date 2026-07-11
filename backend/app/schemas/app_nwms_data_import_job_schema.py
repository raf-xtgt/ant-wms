import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class DataImportJobBase(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)


class DataImportJobCreate(DataImportJobBase):
    uploaded_by: uuid.UUID | None = None
    raw_dataset_urn: str | None = Field(default=None, max_length=255)


class DataImportJobUpdate(BaseModel):
    status: str | None = Field(
        default=None, pattern="^(uploaded|mapping|validating|confirmed|completed|failed)$"
    )
    mapping_json: dict[str, Any] | None = None
    validation_findings: dict[str, Any] | None = None
    generated_script_path: str | None = Field(default=None, max_length=255)
    process_urn: str | None = Field(default=None, max_length=255)
    raw_dataset_urn: str | None = Field(default=None, max_length=255)


class DataImportJobResponse(DataImportJobBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    uploaded_by: uuid.UUID | None
    raw_dataset_urn: str | None
    status: str
    mapping_json: dict[str, Any] | None
    validation_findings: dict[str, Any] | None
    generated_script_path: str | None
    process_urn: str | None
    created_date: datetime

    model_config = {"from_attributes": True}
