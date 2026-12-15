from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ApplicationStatus = Literal[
    "opportunity_identified",
    "candidate_approved_preparation",
    "packet_preparing",
    "packet_ready",
    "candidate_reviewing",
    "candidate_approved_submission",
    "manual_handoff_ready",
    "submitted",
    "outcome_recorded",
    "candidate_rejected",
]
AnswerClassification = Literal["ordinary", "personal", "sensitive", "highly_sensitive"]
ReviewState = Literal["unreviewed", "confirmed"]


class ApplicationAnswerResult(BaseModel):
    answer_id: str
    application_id: str
    vault_entry_id: str | None = None
    question_text: str
    answer_text: str
    classification: AnswerClassification
    review_state: ReviewState
    reviewed_at: datetime | None = None
    created_at: datetime


class ApplicationStatusEventResult(BaseModel):
    old_status: ApplicationStatus | None = None
    new_status: ApplicationStatus
    reason: str | None = None
    created_at: datetime


class ApplicationResult(BaseModel):
    application_id: str
    candidate_id: str
    job_id: str
    tailored_resume_id: str | None = None
    status: ApplicationStatus
    cover_letter_text: str | None = None
    notes: str | None = None
    export_path: str | None = None
    outcome: str | None = None
    rejection_reason: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    history: list[ApplicationStatusEventResult] = Field(default_factory=list)


class AnswerVaultEntryResult(BaseModel):
    vault_entry_id: str
    candidate_id: str
    question_key: str
    question_text: str
    answer_text: str
    classification: AnswerClassification
    source: str
    review_state: ReviewState
    last_confirmed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
