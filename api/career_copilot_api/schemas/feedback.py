"""Feedback API schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

FeedbackCategory = Literal["suggestion", "bug", "other"]


class FeedbackRequest(BaseModel):
    """User-submitted feedback for the public demo maintainer."""

    category: FeedbackCategory = "suggestion"
    message: str = Field(min_length=10, max_length=4000)
    contact: str | None = Field(default=None, max_length=200)
    page_url: str | None = Field(default=None, max_length=500)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        """Normalize the message while rejecting empty feedback."""
        cleaned = value.strip()
        if len(cleaned) < 10:
            raise ValueError("Feedback message must contain at least 10 non-space characters.")
        return cleaned

    @field_validator("contact", "page_url")
    @classmethod
    def optional_text_must_be_header_safe(cls, value: str | None) -> str | None:
        """Reject CR/LF in optional fields used near email headers."""
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if "\r" in cleaned or "\n" in cleaned:
            raise ValueError("Feedback metadata must not contain line breaks.")
        return cleaned


class FeedbackResult(BaseModel):
    """Safe response after feedback delivery."""

    sent: bool
