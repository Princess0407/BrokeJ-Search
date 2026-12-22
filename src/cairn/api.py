from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from cairn.core.exceptions import BrokeJError, ConflictError, NotFoundError
from cairn.discovery.schemas import SourceCreate
from cairn.runtime import Runtime, create_runtime


class IngestRequest(BaseModel):
    resume_path: str


class GitHubProfileRequest(BaseModel):
    username_or_url: str
    authorized: bool
    ownership_confirmed: bool = False


class ClaimCorrectionRequest(BaseModel):
    classification: str | None = None
    note: str = ""


class RejectResumeRequest(BaseModel):
    reason: str = ""


class IdentifyApplicationRequest(BaseModel):
    job_id: str


class StartPreparationRequest(BaseModel):
    tailored_resume_id: str | None = None
    cover_letter_text: str | None = None


class RejectApplicationRequest(BaseModel):
    reason: str = ""


class RecordOutcomeRequest(BaseModel):
    outcome: str


class SetVaultAnswerRequest(BaseModel):
    question_text: str
    answer_text: str
    classification: str


class AttachAnswerRequest(BaseModel):
    question_text: str
    answer_text: str
    classification: str | None = None
    reuse_from_vault: bool = True


def create_app(runtime: Runtime | None = None) -> FastAPI:
    runtime = runtime or create_runtime()
    app = FastAPI(title="BrokeJ-Search API", version="0.1.0")

    @app.exception_handler(BrokeJError)
    async def handle_domain_error(_request: Any, exc: BrokeJError) -> Any:
        if isinstance(exc, NotFoundError):
            status = 404
        elif isinstance(exc, ConflictError):
            status = 409
        else:
            status = 400
        return __import__("fastapi").responses.JSONResponse(
            status_code=status,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def ready() -> dict[str, str]:
        try:
            with runtime.factory() as session:
                session.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(status_code=503, detail="database unavailable") from exc
        return {"status": "ready"}

    @app.get("/candidates/{candidate_id}/profile")
    def profile(candidate_id: str) -> dict[str, Any]:
        return runtime.profiles.get_profile(candidate_id, include_private=False)

    @app.get("/candidates/{candidate_id}/completeness")
    def completeness(candidate_id: str) -> dict[str, Any]:
        return runtime.profiles.validate(candidate_id).model_dump(mode="json")

    @app.get("/candidates/{candidate_id}/skills/{skill_name}/evidence")
    def evidence(candidate_id: str, skill_name: str) -> list[dict[str, Any]]:
        return runtime.profiles.evidence_for_skill(candidate_id, skill_name)

    @app.post("/candidates/{candidate_id}/ingestions")
    def ingest(candidate_id: str, request: IngestRequest) -> dict[str, Any]:
        return runtime.profiles.ingest_resume(candidate_id, Path(request.resume_path)).model_dump(
            mode="json"
        )

    @app.post("/discovery/sources", status_code=201)
    def add_source(source: SourceCreate) -> dict[str, str]:
        return {"id": runtime.discovery.add_source(source)}

    @app.get("/discovery/sources")
    def sources() -> list[dict[str, Any]]:
        return runtime.discovery.list_sources()

    @app.post("/discovery/runs")
    async def run_discovery(
        source_id: Annotated[list[str] | None, Query()] = None,
    ) -> dict[str, Any]:
        return (await runtime.discovery.run(source_id)).model_dump(mode="json")

    @app.get("/discovery/runs/{run_id}")
    def run_status(run_id: str) -> dict[str, Any]:
        return runtime.discovery.run_status(run_id)

    @app.get("/jobs")
    def jobs(
        status: str | None = None, limit: int = Query(default=100, ge=1, le=500)
    ) -> list[dict[str, Any]]:
        return runtime.discovery.list_jobs(status=status, limit=limit)

    @app.get("/jobs/{job_id}")
    def job(job_id: str) -> dict[str, Any]:
        return runtime.discovery.get_job(job_id)

    @app.get("/jobs/{job_id}/requirements")
    def requirements(job_id: str) -> list[dict[str, Any]]:
        return [item.model_dump(mode="json") for item in runtime.evaluation.decompose_job(job_id)]

    @app.post("/candidates/{candidate_id}/jobs/{job_id}/assessment")
    def assess(candidate_id: str, job_id: str) -> dict[str, Any]:
        return runtime.evaluation.assess(candidate_id, job_id).model_dump(mode="json")

    @app.put("/candidates/{candidate_id}/github")
    def configure_github(candidate_id: str, request: GitHubProfileRequest) -> dict[str, Any]:
        return runtime.github.configure(
            candidate_id,
            request.username_or_url,
            authorized=request.authorized,
            ownership_confirmed=request.ownership_confirmed,
        )

    @app.delete("/candidates/{candidate_id}/github", status_code=204)
    def disable_github(candidate_id: str) -> None:
        runtime.github.disable(candidate_id)

    @app.post("/candidates/{candidate_id}/github/reconciliations")
    def reconcile_github_claims(candidate_id: str) -> list[dict[str, Any]]:
        return runtime.github.reconcile_claims(candidate_id)

    @app.patch("/candidates/{candidate_id}/github/reconciliations/{reconciliation_id}")
    def correct_github_claim(
        candidate_id: str,
        reconciliation_id: str,
        request: ClaimCorrectionRequest,
    ) -> dict[str, Any]:
        return runtime.github.correct_claim(
            candidate_id,
            reconciliation_id,
            classification=request.classification,
            note=request.note,
        )

    @app.post("/candidates/{candidate_id}/jobs/{job_id}/resume", status_code=201)
    def generate_resume(candidate_id: str, job_id: str) -> dict[str, Any]:
        return runtime.tailoring.generate(candidate_id, job_id).model_dump(mode="json")

    @app.get("/candidates/{candidate_id}/resumes")
    def list_resumes(candidate_id: str) -> list[dict[str, Any]]:
        return [
            r.model_dump(mode="json") for r in runtime.tailoring.list_for_candidate(candidate_id)
        ]

    @app.get("/candidates/{candidate_id}/resumes/{resume_id}")
    def get_resume(candidate_id: str, resume_id: str) -> dict[str, Any]:
        return runtime.tailoring.get(resume_id).model_dump(mode="json")

    @app.post("/candidates/{candidate_id}/resumes/{resume_id}/approve")
    def approve_resume(candidate_id: str, resume_id: str) -> dict[str, Any]:
        return runtime.tailoring.approve(resume_id).model_dump(mode="json")

    @app.post("/candidates/{candidate_id}/resumes/{resume_id}/reject")
    def reject_resume(
        candidate_id: str, resume_id: str, request: RejectResumeRequest
    ) -> dict[str, Any]:
        return runtime.tailoring.reject(resume_id, request.reason).model_dump(mode="json")

    @app.get("/notifications/pending")
    def notifications_pending() -> list[dict[str, Any]]:
        return [n.model_dump(mode="json") for n in runtime.notifications.list_pending()]

    @app.post("/candidates/{candidate_id}/applications", status_code=201)
    def identify_application(
        candidate_id: str, request: IdentifyApplicationRequest
    ) -> dict[str, Any]:
        return runtime.applications.identify(candidate_id, request.job_id).model_dump(mode="json")

    @app.get("/candidates/{candidate_id}/applications")
    def list_applications(candidate_id: str) -> list[dict[str, Any]]:
        return [
            a.model_dump(mode="json") for a in runtime.applications.list_for_candidate(candidate_id)
        ]

    @app.get("/applications/{application_id}")
    def get_application(application_id: str) -> dict[str, Any]:
        return runtime.applications.get(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/approve-preparation")
    def approve_preparation(application_id: str) -> dict[str, Any]:
        return runtime.applications.approve_preparation(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/start-preparation")
    def start_preparation(application_id: str, request: StartPreparationRequest) -> dict[str, Any]:
        return runtime.applications.start_preparation(
            application_id, request.tailored_resume_id, request.cover_letter_text
        ).model_dump(mode="json")

    @app.post("/applications/{application_id}/mark-packet-ready")
    def mark_packet_ready(application_id: str) -> dict[str, Any]:
        return runtime.applications.mark_packet_ready(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/start-review")
    def start_review(application_id: str) -> dict[str, Any]:
        return runtime.applications.start_review(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/approve-submission")
    def approve_submission(application_id: str) -> dict[str, Any]:
        return runtime.applications.approve_submission(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/prepare-handoff")
    def prepare_handoff(application_id: str) -> dict[str, Any]:
        return runtime.applications.prepare_handoff(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/confirm-submitted")
    def confirm_submitted(application_id: str) -> dict[str, Any]:
        return runtime.applications.confirm_submitted(application_id).model_dump(mode="json")

    @app.post("/applications/{application_id}/outcome")
    def record_outcome(application_id: str, request: RecordOutcomeRequest) -> dict[str, Any]:
        return runtime.applications.record_outcome(application_id, request.outcome).model_dump(
            mode="json"
        )

    @app.post("/applications/{application_id}/reject")
    def reject_application(
        application_id: str, request: RejectApplicationRequest
    ) -> dict[str, Any]:
        return runtime.applications.reject(application_id, request.reason).model_dump(mode="json")

    @app.put("/candidates/{candidate_id}/answer-vault")
    def set_vault_answer(candidate_id: str, request: SetVaultAnswerRequest) -> dict[str, Any]:
        return runtime.applications.set_vault_answer(
            candidate_id, request.question_text, request.answer_text, request.classification
        ).model_dump(mode="json")

    @app.get("/candidates/{candidate_id}/answer-vault")
    def list_vault_answers(candidate_id: str) -> list[dict[str, Any]]:
        return [
            a.model_dump(mode="json") for a in runtime.applications.list_vault_answers(candidate_id)
        ]

    @app.post("/applications/{application_id}/answers", status_code=201)
    def attach_answer(application_id: str, request: AttachAnswerRequest) -> dict[str, Any]:
        return runtime.applications.attach_answer(
            application_id,
            request.question_text,
            request.answer_text,
            request.classification,
            request.reuse_from_vault,
        ).model_dump(mode="json")

    @app.get("/applications/{application_id}/answers")
    def list_answers(application_id: str) -> list[dict[str, Any]]:
        return [
            a.model_dump(mode="json") for a in runtime.applications.list_answers(application_id)
        ]

    @app.post("/applications/{application_id}/answers/{answer_id}/review")
    def review_answer(application_id: str, answer_id: str) -> dict[str, Any]:
        return runtime.applications.review_answer(answer_id).model_dump(mode="json")

    return app


app = create_app()
