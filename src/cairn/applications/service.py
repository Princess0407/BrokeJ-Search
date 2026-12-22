from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from cairn.core.config import Settings
from cairn.core.exceptions import ConflictError, NotFoundError
from cairn.database.models import (
    AnswerVaultEntry,
    Application,
    ApplicationAnswer,
    ApplicationStatusEvent,
    Candidate,
    Job,
    TailoredResume,
    new_id,
    utcnow,
)

from .schemas import (
    AnswerVaultEntryResult,
    ApplicationAnswerResult,
    ApplicationResult,
    ApplicationStatusEventResult,
)

# Listing lifecycle (jobs.status) and material lifecycle (tailored_resumes.approval_status)
# are independent of this state machine. See docs/data_model.md state machine 3.
_TRANSITIONS: dict[str, set[str]] = {
    "opportunity_identified": {"candidate_approved_preparation"},
    "candidate_approved_preparation": {"packet_preparing"},
    "packet_preparing": {"packet_ready"},
    "packet_ready": {"candidate_reviewing"},
    "candidate_reviewing": {"candidate_approved_submission"},
    "candidate_approved_submission": {"manual_handoff_ready"},
    "manual_handoff_ready": {"submitted"},
    "submitted": {"outcome_recorded"},
}
_TERMINAL = {"outcome_recorded", "candidate_rejected"}
_OUTCOMES = {"offer", "rejected_by_employer", "no_response", "withdrawn"}
_CLASSIFICATIONS = {"ordinary", "personal", "sensitive", "highly_sensitive"}

# Heuristic safety net only — not a complete credential/PII detector.
# shortcut: keyword match on the question text; a differently-worded prompt for the
# same prohibited field slips through. Upgrade to a reviewed denylist if this proves
# insufficient in practice.
_PROHIBITED_QUESTION_PATTERNS = (
    re.compile(r"password", re.IGNORECASE),
    re.compile(r"\bo\.?t\.?p\b", re.IGNORECASE),
    re.compile(r"one[- ]time (pass(code|word)?|code)", re.IGNORECASE),
    re.compile(r"(verification|security) code", re.IGNORECASE),
    re.compile(r"social security", re.IGNORECASE),
    re.compile(r"\bssn\b", re.IGNORECASE),
    re.compile(r"passport (number|no\.?)", re.IGNORECASE),
    re.compile(r"driver'?s? licen[sc]e (number|no\.?)", re.IGNORECASE),
    re.compile(r"national (id|identification) (number|no\.?)", re.IGNORECASE),
    re.compile(r"\b(tax id|ein|itin)\b", re.IGNORECASE),
    re.compile(r"\bpin\s*code\b", re.IGNORECASE),
    re.compile(r"\bcvv\b", re.IGNORECASE),
    re.compile(r"credit card (number|no\.?)", re.IGNORECASE),
    re.compile(r"bank account (number|no\.?)", re.IGNORECASE),
    re.compile(r"routing number", re.IGNORECASE),
)


def _question_key(question_text: str) -> str:
    normalized = re.sub(r"\s+", " ", question_text.strip().casefold())
    return hashlib.sha256(normalized.encode()).hexdigest()


def _reject_prohibited_question(question_text: str) -> None:
    for pattern in _PROHIBITED_QUESTION_PATTERNS:
        if pattern.search(question_text):
            raise ValueError(
                "Refusing to store a reusable vault answer for a credential or "
                "government-ID question. Handle this field manually per application."
            )


class ApplicationService:
    """Application packet lifecycle. Never submits anything automatically.

    Three distinct human approval gates precede submission:
    preparation (candidate_approved_preparation), material review
    (candidate_reviewing -> candidate_approved_submission), and the final
    `confirm_submitted` call, which is the only way `status` becomes
    `submitted` and is never inferred.
    """

    def __init__(self, factory: sessionmaker[Session], settings: Settings) -> None:
        self.factory = factory
        self.settings = settings

    # --- lifecycle ---

    def identify(self, candidate_id: str, job_id: str) -> ApplicationResult:
        """Record candidate interest in an opportunity. Idempotent: returns the
        existing non-terminal application for this candidate/job pair if one exists,
        even when two callers race to identify the same pair concurrently — a
        partial unique index (migration 0007) backs this at the database level."""
        try:
            with self.factory.begin() as session:
                candidate = session.get(Candidate, candidate_id)
                if not candidate:
                    raise NotFoundError("Candidate not found")
                if not session.get(Job, job_id):
                    raise NotFoundError("Job not found")

                existing = session.scalar(
                    select(Application).where(
                        Application.candidate_id == candidate_id,
                        Application.job_id == job_id,
                        Application.status.not_in(_TERMINAL),
                    )
                )
                if existing:
                    return self._to_result(existing)

                row = Application(
                    id=new_id(),
                    candidate_id=candidate_id,
                    job_id=job_id,
                    status="opportunity_identified",
                )
                session.add(row)
                session.flush()
                session.add(
                    ApplicationStatusEvent(
                        application_id=row.id,
                        old_status=None,
                        new_status="opportunity_identified",
                        reason="identified",
                    )
                )
                session.flush()
                return self._to_result(row)
        except IntegrityError:
            # Lost the race to a concurrent identify() for the same pair; the
            # unique index guarantees a winner now exists. Return it instead of
            # raising, so identify() stays idempotent under concurrency too.
            with self.factory() as session:
                existing = session.scalar(
                    select(Application).where(
                        Application.candidate_id == candidate_id,
                        Application.job_id == job_id,
                        Application.status.not_in(_TERMINAL),
                    )
                )
                if not existing:
                    raise
                return self._to_result(existing)

    def approve_preparation(self, application_id: str) -> ApplicationResult:
        return self._transition(
            application_id, "candidate_approved_preparation", "candidate approved preparation"
        )

    def start_preparation(
        self,
        application_id: str,
        tailored_resume_id: str | None = None,
        cover_letter_text: str | None = None,
    ) -> ApplicationResult:
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            if tailored_resume_id is not None:
                resume = session.get(TailoredResume, tailored_resume_id)
                if not resume:
                    raise NotFoundError("Tailored resume not found")
                if resume.candidate_id != app.candidate_id or resume.job_id != app.job_id:
                    raise ValueError(
                        "Tailored resume does not belong to this application's candidate/job"
                    )
                app.tailored_resume_id = tailored_resume_id
            if cover_letter_text is not None:
                app.cover_letter_text = cover_letter_text
            self._apply_transition(session, app, "packet_preparing", "packet preparation started")
            return self._to_result(app)

    def mark_packet_ready(self, application_id: str) -> ApplicationResult:
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            if app.tailored_resume_id:
                resume = session.get(TailoredResume, app.tailored_resume_id)
                if not resume or resume.approval_status != "approved":
                    raise ValueError(
                        "Cannot mark packet ready: attached resume is not candidate-approved"
                    )
            self._apply_transition(session, app, "packet_ready", "packet ready for review")
            return self._to_result(app)

    def start_review(self, application_id: str) -> ApplicationResult:
        return self._transition(application_id, "candidate_reviewing", "candidate reviewing packet")

    def approve_submission(self, application_id: str) -> ApplicationResult:
        """Final pre-handoff consent gate — distinct from `confirm_submitted`."""
        return self._transition(
            application_id, "candidate_approved_submission", "candidate approved submission"
        )

    def prepare_handoff(self, application_id: str) -> ApplicationResult:
        """Build the manual submission packet. Never submits anything.

        Refuses to export while any sensitive/personal answer on this
        application is still unreviewed — review_answer() must be called
        first for each one.
        """
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            manifest = self._build_manifest(session, app)
            if manifest["unreviewed_sensitive_fields_warning"]:
                raise ValueError(
                    "Cannot export: unreviewed sensitive/personal answers present: "
                    + ", ".join(manifest["unreviewed_sensitive_fields_warning"])
                )
            export_dir = self.settings.source_storage / "applications" / app.id
            if export_dir.is_symlink():
                raise RuntimeError(
                    f"Refusing to export: {export_dir} is a symlink, not a real directory "
                    "this service created."
                )
            export_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            storage_root = self.settings.source_storage.resolve()
            if not export_dir.resolve().is_relative_to(storage_root):
                raise RuntimeError(
                    f"Refusing to export: {export_dir} resolves outside source_storage."
                )
            manifest_path = export_dir / "manifest.json"
            self._write_manifest_atomically(export_dir, manifest_path, manifest)
            app.export_path = str(manifest_path)
            self._apply_transition(
                session, app, "manual_handoff_ready", "manual handoff packet prepared"
            )
            return self._to_result(app)

    @staticmethod
    def _write_manifest_atomically(
        export_dir: Any, manifest_path: Any, manifest: dict[str, Any]
    ) -> None:
        """Write with mode 0600 from creation (no permissive window) and rename
        into place atomically, so a concurrent reader or a crash mid-write never
        sees a partial or over-permissive file."""
        fd, tmp_path = tempfile.mkstemp(dir=export_dir, prefix=".manifest-", suffix=".tmp")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as handle:
                json.dump(manifest, handle, indent=2, default=str)
            os.replace(tmp_path, manifest_path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def confirm_submitted(self, application_id: str) -> ApplicationResult:
        """The only path to `submitted`. Requires explicit candidate confirmation —
        never inferred from a scheduled task, notification, or silence."""
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            self._apply_transition(session, app, "submitted", "candidate confirmed submission")
            app.submitted_at = utcnow()
            return self._to_result(app)

    def record_outcome(self, application_id: str, outcome: str) -> ApplicationResult:
        if outcome not in _OUTCOMES:
            raise ValueError(f"Unknown outcome {outcome!r}; expected one of {sorted(_OUTCOMES)}")
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            app.outcome = outcome
            self._apply_transition(session, app, "outcome_recorded", f"outcome: {outcome}")
            return self._to_result(app)

    def reject(self, application_id: str, reason: str = "") -> ApplicationResult:
        """Idempotent: rejecting an already-rejected application is a no-op.

        The status flip is a single atomic `UPDATE ... WHERE status NOT IN
        (...)` rather than a Python-level read-then-write, so two concurrent
        reject() calls for the same application can't both pass the
        "not already rejected" check before either commits -- SQLite
        evaluates the WHERE clause against the live row at execute time, not
        against a value either caller read earlier, so only one call ever
        records the transition event. Found via a 32-caller concurrency test
        in the adversarial testing programme: the prior read-then-write
        version let every racing caller append its own duplicate
        `candidate_rejected` ApplicationStatusEvent row even though the
        final `status` column always converged correctly.
        """
        with self.factory.begin() as session:
            old_status = self._get_locked(session, application_id).status
            result = session.execute(
                update(Application)
                .where(
                    Application.id == application_id,
                    Application.status.not_in({"candidate_rejected", "outcome_recorded"}),
                )
                .values(status="candidate_rejected", rejection_reason=reason or None)
            )
            if result.rowcount == 1:  # type: ignore[attr-defined]
                session.add(
                    ApplicationStatusEvent(
                        application_id=application_id,
                        old_status=old_status,
                        new_status="candidate_rejected",
                        reason=reason or "candidate rejected",
                    )
                )
                return self._to_result(self._get_locked(session, application_id))
            refreshed = self._get_locked(session, application_id)
            if refreshed.status == "candidate_rejected":
                return self._to_result(refreshed)
            raise ConflictError("Cannot reject an application with a recorded outcome")

    def get(self, application_id: str) -> ApplicationResult:
        with self.factory() as session:
            return self._to_result(self._get_locked(session, application_id))

    def list_for_candidate(self, candidate_id: str) -> list[ApplicationResult]:
        with self.factory() as session:
            rows = list(
                session.scalars(
                    select(Application)
                    .where(Application.candidate_id == candidate_id)
                    .order_by(Application.created_at.desc())
                )
            )
            return [self._to_result(r) for r in rows]

    # --- answer vault ---

    def set_vault_answer(
        self,
        candidate_id: str,
        question_text: str,
        answer_text: str,
        classification: str,
    ) -> AnswerVaultEntryResult:
        if classification not in _CLASSIFICATIONS:
            raise ValueError(f"Unknown classification {classification!r}")
        _reject_prohibited_question(question_text)
        key = _question_key(question_text)
        with self.factory.begin() as session:
            if not session.get(Candidate, candidate_id):
                raise NotFoundError("Candidate not found")
            existing = session.scalar(
                select(AnswerVaultEntry).where(
                    AnswerVaultEntry.candidate_id == candidate_id,
                    AnswerVaultEntry.question_key == key,
                )
            )
            if existing:
                existing.answer_text = answer_text
                existing.classification = classification
                existing.review_state = "unreviewed"
                existing.last_confirmed_at = None
                row = existing
            else:
                row = AnswerVaultEntry(
                    id=new_id(),
                    candidate_id=candidate_id,
                    question_key=key,
                    question_text=question_text,
                    answer_text=answer_text,
                    classification=classification,
                )
                session.add(row)
            session.flush()
            return self._vault_to_result(row)

    def confirm_vault_answer(self, vault_entry_id: str) -> AnswerVaultEntryResult:
        with self.factory.begin() as session:
            row = session.get(AnswerVaultEntry, vault_entry_id)
            if not row:
                raise NotFoundError("Vault entry not found")
            row.review_state = "confirmed"
            row.last_confirmed_at = utcnow()
            return self._vault_to_result(row)

    def list_vault_answers(self, candidate_id: str) -> list[AnswerVaultEntryResult]:
        with self.factory() as session:
            rows = list(
                session.scalars(
                    select(AnswerVaultEntry).where(AnswerVaultEntry.candidate_id == candidate_id)
                )
            )
            return [self._vault_to_result(r) for r in rows]

    def attach_answer(
        self,
        application_id: str,
        question_text: str,
        answer_text: str,
        classification: str | None = None,
        reuse_from_vault: bool = True,
    ) -> ApplicationAnswerResult:
        """Attach an answer to one application. Application answers are never
        shared across applications; reusing a vault entry copies its value in,
        it does not link live state across unrelated applications. A sensitive
        or highly-sensitive classification is never carried over as already
        reviewed — `review_state` always starts `unreviewed` for those tiers,
        even when copied from a previously confirmed vault entry."""
        if classification is not None and classification not in _CLASSIFICATIONS:
            raise ValueError(f"Unknown classification {classification!r}")
        _reject_prohibited_question(question_text)
        key = _question_key(question_text)
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            vault_entry_id: str | None = None
            resolved_classification = classification
            if reuse_from_vault:
                vault_entry = session.scalar(
                    select(AnswerVaultEntry).where(
                        AnswerVaultEntry.candidate_id == app.candidate_id,
                        AnswerVaultEntry.question_key == key,
                    )
                )
                if vault_entry:
                    vault_entry_id = vault_entry.id
                    answer_text = vault_entry.answer_text
                    # The vault's own classification is authoritative, never the caller's.
                    resolved_classification = vault_entry.classification
            if resolved_classification is None:
                raise ValueError("classification is required when no vault entry exists")
            review_state = "confirmed" if resolved_classification == "ordinary" else "unreviewed"
            row = ApplicationAnswer(
                id=new_id(),
                application_id=application_id,
                vault_entry_id=vault_entry_id,
                question_text=question_text,
                answer_text=answer_text,
                classification=resolved_classification,
                review_state=review_state,
                reviewed_at=utcnow() if review_state == "confirmed" else None,
            )
            session.add(row)
            session.flush()
            return self._answer_to_result(row)

    def review_answer(self, answer_id: str) -> ApplicationAnswerResult:
        """Per-application review gate. Required before a sensitive/personal
        answer may be included in the exported handoff packet."""
        with self.factory.begin() as session:
            row = session.get(ApplicationAnswer, answer_id)
            if not row:
                raise NotFoundError("Application answer not found")
            row.review_state = "confirmed"
            row.reviewed_at = utcnow()
            if row.vault_entry_id:
                vault_entry = session.get(AnswerVaultEntry, row.vault_entry_id)
                if vault_entry:
                    vault_entry.review_state = "confirmed"
                    vault_entry.last_confirmed_at = row.reviewed_at
            return self._answer_to_result(row)

    def list_answers(self, application_id: str) -> list[ApplicationAnswerResult]:
        with self.factory() as session:
            rows = list(
                session.scalars(
                    select(ApplicationAnswer).where(
                        ApplicationAnswer.application_id == application_id
                    )
                )
            )
            return [self._answer_to_result(r) for r in rows]

    # --- internal ---

    def _transition(self, application_id: str, target: str, reason: str) -> ApplicationResult:
        with self.factory.begin() as session:
            app = self._get_locked(session, application_id)
            self._apply_transition(session, app, target, reason)
            return self._to_result(app)

    def _apply_transition(
        self, session: Session, app: Application, target: str, reason: str
    ) -> None:
        allowed = _TRANSITIONS.get(app.status, set())
        if app.status == target:
            raise ConflictError(f"Application is already in status '{target}'")
        if target not in allowed:
            raise ValueError(f"Cannot transition application from '{app.status}' to '{target}'")
        old = app.status
        app.status = target
        session.add(
            ApplicationStatusEvent(
                application_id=app.id, old_status=old, new_status=target, reason=reason
            )
        )

    def _get_locked(self, session: Session, application_id: str) -> Application:
        app = session.get(Application, application_id)
        if not app:
            raise NotFoundError("Application not found")
        return app

    def _build_manifest(self, session: Session, app: Application) -> dict[str, Any]:
        job = session.get(Job, app.job_id)
        resume = (
            session.get(TailoredResume, app.tailored_resume_id) if app.tailored_resume_id else None
        )
        answers = list(
            session.scalars(
                select(ApplicationAnswer).where(ApplicationAnswer.application_id == app.id)
            )
        )
        unreviewed_sensitive = [
            a.question_text
            for a in answers
            if a.classification != "ordinary" and a.review_state != "confirmed"
        ]
        return {
            "application_id": app.id,
            "candidate_id": app.candidate_id,
            "job": {
                "job_id": job.id if job else None,
                "title": job.title if job else None,
                "company_name": job.company_name if job else None,
                "canonical_application_url": job.canonical_application_url if job else None,
            },
            "cover_letter_text": app.cover_letter_text,
            "tailored_resume": (
                {"resume_id": resume.id, "pdf_path": resume.pdf_path} if resume else None
            ),
            "answers": [
                {
                    "question_text": a.question_text,
                    "answer_text": a.answer_text,
                    "classification": a.classification,
                    "review_state": a.review_state,
                }
                for a in answers
            ],
            "unreviewed_sensitive_fields_warning": unreviewed_sensitive,
            "manual_handoff_instructions": (
                "Review this packet and the referenced resume PDF, then submit the "
                "application yourself on the employer's site. Cairn does not submit "
                "applications. Call confirm_submitted only after you have done so."
            ),
            "generated_at": utcnow().isoformat(),
        }

    def _to_result(self, row: Application) -> ApplicationResult:
        history = sorted(row.history, key=lambda e: e.created_at)
        return ApplicationResult(
            application_id=row.id,
            candidate_id=row.candidate_id,
            job_id=row.job_id,
            tailored_resume_id=row.tailored_resume_id,
            status=row.status,
            cover_letter_text=row.cover_letter_text,
            notes=row.notes,
            export_path=row.export_path,
            outcome=row.outcome,
            rejection_reason=row.rejection_reason,
            submitted_at=row.submitted_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
            history=[
                ApplicationStatusEventResult(
                    old_status=e.old_status,
                    new_status=e.new_status,
                    reason=e.reason,
                    created_at=e.created_at,
                )
                for e in history
            ],
        )

    def _vault_to_result(self, row: AnswerVaultEntry) -> AnswerVaultEntryResult:
        return AnswerVaultEntryResult(
            vault_entry_id=row.id,
            candidate_id=row.candidate_id,
            question_key=row.question_key,
            question_text=row.question_text,
            answer_text=row.answer_text,
            classification=row.classification,
            source=row.source,
            review_state=row.review_state,
            last_confirmed_at=row.last_confirmed_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _answer_to_result(self, row: ApplicationAnswer) -> ApplicationAnswerResult:
        return ApplicationAnswerResult(
            answer_id=row.id,
            application_id=row.application_id,
            vault_entry_id=row.vault_entry_id,
            question_text=row.question_text,
            answer_text=row.answer_text,
            classification=row.classification,
            review_state=row.review_state,
            reviewed_at=row.reviewed_at,
            created_at=row.created_at,
        )
