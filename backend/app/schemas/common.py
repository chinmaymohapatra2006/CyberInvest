"""Shared API response schemas."""

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    """Standardized safe error payload returned by global exception handlers."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error_code: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=512)
    correlation_id: str | None = Field(default=None, max_length=64)
