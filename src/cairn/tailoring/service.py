from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from cairn.core.config import Settings
from cairn.core.exceptions import NotFoundError
from cairn.database.models import (
    Candidate,
    CandidateDetail,
    DerivationInput,
    DerivationRecord,
    Job,
    TailoredResume,
    new_id,
    utcnow,
)

from .compiler import compile_pdf
from .engine import ENGINE_VERSION, TailoringEngine
from .latex_adapter import LatexAdapter, TemplateRenderError
from .schemas import (
    CompilationResult,
    TailoredResumeResult,
    TailoringChangeReport,
    TailoringPlan,
)


class TailoringService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        settings: Settings,
        engine: TailoringEngine | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self._engine = engine or TailoringEngine()
        self._adapter = LatexAdapter()

    # Default template location — populated during M5 follow-up; excluded from git via data/
    _DEFAULT_TEMPLATE = (
        Path(__file__).resolve().parents[4] / "data" / "templates" / "original_template.tex"
    )

    def generate(
        self,
        candidate_id: str,
        job_id: str,
        template_path: Path | None = None,
    ) -> TailoredResumeResult:
        """Generate a tailored resume. Idempotent: same candidate/job/profile/engine → same record."""  # noqa: E501
        if template_path is None and self._DEFAULT_TEMPLATE.exists():
            template_path = self._DEFAULT_TEMPLATE
        with self.factory.begin() as session:
            candidate = session.get(Candidate, candidate_id)
            job = session.get(Job, job_id)
            if not candidate or not candidate.current_profile_version_id:
                raise NotFoundError("Candidate profile not found")
            if not job:
                raise NotFoundError("Job not found")

            pv_id = candidate.current_profile_version_id

            # Return existing record if already generated for same inputs
            existing = session.scalar(
                select(TailoredResume).where(
                    TailoredResume.candidate_id == candidate_id,
                    TailoredResume.job_id == job_id,
                    TailoredResume.profile_version_id == pv_id,
                    TailoredResume.engine_version == ENGINE_VERSION,
                )
            )
            if existing and existing.approval_status == "approved":
                return self._to_result(existing)

            plan = self._engine.build_plan(session, candidate_id, job_id)

            detail_row = session.scalar(
                select(CandidateDetail).where(CandidateDetail.profile_version_id == pv_id)
            )
            detail = {}
            if detail_row:
                detail = {
                    "professional_name": detail_row.professional_name,
                    "email": detail_row.email,
                    "phone": detail_row.phone,
                    "linkedin_url": detail_row.linkedin_url,
                    "github_url": detail_row.github_url,
                }

            # Render LaTeX
            source_tex: str | None = None
            render_error: str | None = None
            try:
                source_tex = self._adapter.render(plan, template_path, detail)
            except TemplateRenderError as exc:
                render_error = str(exc)

            # Compile PDF
            if source_tex:
                artifacts_dir = self.settings.source_storage / "resumes" / new_id()
                compilation = compile_pdf(source_tex, artifacts_dir)
            elif template_path is not None:
                compilation = CompilationResult(
                    status="no_template",
                    log=render_error or "Template render failed.",
                )
            else:
                compilation = CompilationResult(
                    status="no_template",
                    log=(
                        "No LaTeX template provided. "
                        "Supply a .tex template with %%BROKEJ:section%% markers."
                    ),
                )

            change_report = self._build_change_report(plan, session)
            plan_json = plan.model_dump(mode="json")
            tex_hash = hashlib.sha256(source_tex.encode()).hexdigest()[:16] if source_tex else None

            # P3 provenance integration: a relational record of exactly which profile
            # version (and template, if any) produced this generation, mirroring the
            # pattern evaluation.service already uses for qualification_assessments.
            derivation_rec = DerivationRecord(engine_version=ENGINE_VERSION)
            session.add(derivation_rec)
            session.flush()
            session.add(
                DerivationInput(derivation_record_id=derivation_rec.id, profile_version_id=pv_id)
            )
            session.flush()

            if existing:
                # Update in place (not approved, so safe to regenerate)
                existing.content_snapshot = plan_json
                existing.source_tex = source_tex
                existing.source_tex_hash = tex_hash
                existing.compilation_status = compilation.status
                existing.compilation_log = compilation.log
                existing.pdf_path = compilation.pdf_path
                existing.change_report = change_report.model_dump(mode="json")
                existing.derivation_record_id = derivation_rec.id
                row = existing
            else:
                row = TailoredResume(
                    id=new_id(),
                    candidate_id=candidate_id,
                    job_id=job_id,
                    profile_version_id=pv_id,
                    derivation_record_id=derivation_rec.id,
                    engine_version=ENGINE_VERSION,
                    content_snapshot=plan_json,
                    source_tex=source_tex,
                    source_tex_hash=tex_hash,
                    compilation_status=compilation.status,
                    compilation_log=compilation.log,
                    pdf_path=compilation.pdf_path,
                    change_report=change_report.model_dump(mode="json"),
                    approval_status="pending_review",
                )
                session.add(row)
            session.flush()
            return self._to_result(row)

    def get(self, resume_id: str) -> TailoredResumeResult:
        with self.factory() as session:
            row = session.get(TailoredResume, resume_id)
            if not row:
                raise NotFoundError("Tailored resume not found")
            return self._to_result(row)

    def list_for_candidate(self, candidate_id: str) -> list[TailoredResumeResult]:
        with self.factory() as session:
            rows = list(
                session.scalars(
                    select(TailoredResume)
                    .where(TailoredResume.candidate_id == candidate_id)
                    .order_by(TailoredResume.created_at.desc())
                )
            )
            return [self._to_result(r) for r in rows]

    def approve(self, resume_id: str) -> TailoredResumeResult:
        with self.factory.begin() as session:
            row = session.get(TailoredResume, resume_id)
            if not row:
                raise NotFoundError("Tailored resume not found")
            row.approval_status = "approved"
            row.approved_at = utcnow()
            return self._to_result(row)

    def reject(self, resume_id: str, reason: str = "") -> TailoredResumeResult:
        with self.factory.begin() as session:
            row = session.get(TailoredResume, resume_id)
            if not row:
                raise NotFoundError("Tailored resume not found")
            if row.approval_status == "approved":
                raise ValueError("Cannot reject an approved resume")
            row.approval_status = "rejected"
            if reason:
                row.change_report = {**row.change_report, "rejection_reason": reason}
            return self._to_result(row)

    def _build_change_report(self, plan: TailoringPlan, session: Session) -> TailoringChangeReport:
        from cairn.database.models import ProfileEntity

        all_entities = list(
            session.scalars(
                select(ProfileEntity).where(
                    ProfileEntity.profile_version_id == plan.profile_version_id
                )
            )
        )
        included_ids = (
            {e.entity_id for e in plan.selected_experiences}
            | {e.entity_id for e in plan.selected_projects}
            | {e.entity_id for e in plan.selected_education}
            | {e.entity_id for e in plan.selected_open_source}
            | {e.entity_id for e in plan.selected_achievements}
        )
        included = [
            {"entity_id": e.id, "entity_type": e.entity_type, "identity_key": e.identity_key}
            for e in all_entities
            if e.id in included_ids
        ]
        excluded = [
            {"entity_id": e.id, "entity_type": e.entity_type, "identity_key": e.identity_key}
            for e in all_entities
            if e.id not in included_ids
        ]
        satisfied = sum(1 for c in plan.requirements_addressed if c.coverage_status == "satisfied")
        return TailoringChangeReport(
            plan=plan,
            entities_included=included,
            entities_excluded=excluded,
            requirements_addressed=satisfied,
            requirements_missing=len(plan.requirements_missing),
            unsupported_claims=plan.requirements_unsupported,
            generated_at=utcnow(),
        )

    def _to_result(self, row: TailoredResume) -> TailoredResumeResult:
        report = TailoringChangeReport.model_validate(row.change_report)
        compilation = CompilationResult(
            status=row.compilation_status,
            log=row.compilation_log or "",
            pdf_path=row.pdf_path,
        )
        return TailoredResumeResult(
            resume_id=row.id,
            candidate_id=row.candidate_id,
            job_id=row.job_id,
            profile_version_id=row.profile_version_id,
            derivation_record_id=row.derivation_record_id,
            engine_version=row.engine_version,
            source_tex=row.source_tex,
            compilation=compilation,
            change_report=report,
            approval_status=row.approval_status,
            generated_at=row.created_at,
        )
