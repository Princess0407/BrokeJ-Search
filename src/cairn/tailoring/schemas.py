from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SelectedEntity(BaseModel):
    entity_id: str
    entity_type: str
    display_order: int
    statements: list[str]
    relevance_score: float = Field(ge=0, le=1)
    supporting_requirements: list[str]
    metadata: dict = Field(default_factory=dict)


class SelectedSkill(BaseModel):
    skill_name: str
    evidence_classification: str
    verification_status: str
    supporting_entity_ids: list[str]
    category: str = "other"


class RequirementCoverage(BaseModel):
    requirement_id: str
    requirement_text: str
    coverage_status: Literal["satisfied", "partial", "unsupported", "missing"]
    supporting_entity_ids: list[str]
    evidence_classification: str


class TailoringPlan(BaseModel):
    candidate_id: str
    job_id: str
    profile_version_id: str
    engine_version: str
    selected_experiences: list[SelectedEntity] = Field(default_factory=list)
    selected_projects: list[SelectedEntity] = Field(default_factory=list)
    selected_education: list[SelectedEntity] = Field(default_factory=list)
    selected_skills: list[SelectedSkill] = Field(default_factory=list)
    selected_open_source: list[SelectedEntity] = Field(default_factory=list)
    selected_achievements: list[SelectedEntity] = Field(default_factory=list)
    objective_summary: str | None = None
    requirements_addressed: list[RequirementCoverage] = Field(default_factory=list)
    requirements_missing: list[str] = Field(default_factory=list)
    requirements_unsupported: list[str] = Field(default_factory=list)


class TailoringChangeReport(BaseModel):
    plan: TailoringPlan
    entities_included: list[dict] = Field(default_factory=list)
    entities_excluded: list[dict] = Field(default_factory=list)
    requirements_addressed: int = 0
    requirements_missing: int = 0
    unsupported_claims: list[str] = Field(default_factory=list)
    generated_at: datetime


class CompilationResult(BaseModel):
    status: Literal["succeeded", "failed", "no_compiler", "no_template"]
    log: str = ""
    pdf_path: str | None = None


class TailoredResumeResult(BaseModel):
    resume_id: str
    candidate_id: str
    job_id: str
    profile_version_id: str
    derivation_record_id: str | None = None
    engine_version: str
    source_tex: str | None = None
    compilation: CompilationResult
    change_report: TailoringChangeReport
    approval_status: Literal["pending_review", "approved", "rejected"] = "pending_review"
    generated_at: datetime
