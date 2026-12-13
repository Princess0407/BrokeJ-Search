"""Answer vault: classification, reuse gating, and prohibited-field refusal."""

from __future__ import annotations

import pytest

from cairn.runtime import Runtime

from .helpers import seed_candidate_only, seed_job


@pytest.mark.parametrize(
    "question",
    [
        "What is your account password?",
        "Please enter the OTP sent to your phone",
        "What is your Social Security Number?",
        "Passport number",
        "Driver's license number",
        "Enter the verification code we texted you",  # alternate phrasing for OTP
        "National ID number",
        "Tax ID (EIN)",
        "Credit card number",
        "Bank account number",
        "Routing number",
        "CVV",
    ],
)
def test_prohibited_questions_are_refused(runtime: Runtime, question: str) -> None:
    seed_candidate_only(runtime)
    with pytest.raises(ValueError):
        runtime.applications.set_vault_answer("candidate", question, "secret", "sensitive")


def test_set_vault_answer_upserts_by_normalized_question(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    first = runtime.applications.set_vault_answer(
        "candidate", "Why do you want this role?", "Because I love it.", "ordinary"
    )
    second = runtime.applications.set_vault_answer(
        "candidate", "  why do you want this role?  ", "Updated answer.", "personal"
    )

    assert first.vault_entry_id == second.vault_entry_id
    assert second.answer_text == "Updated answer."
    assert second.classification == "personal"

    all_answers = runtime.applications.list_vault_answers("candidate")
    assert len(all_answers) == 1


def test_updating_vault_entry_resets_review_state(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    entry = runtime.applications.set_vault_answer(
        "candidate", "Disability status?", "Prefer not to say", "sensitive"
    )
    runtime.applications.confirm_vault_answer(entry.vault_entry_id)

    updated = runtime.applications.set_vault_answer(
        "candidate", "Disability status?", "Updated answer", "sensitive"
    )
    assert updated.review_state == "unreviewed"
    assert updated.last_confirmed_at is None


def test_ordinary_answer_auto_confirms_when_attached(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)

    answer = runtime.applications.attach_answer(
        app.application_id, "What is your preferred start date?", "Immediately", "ordinary"
    )
    assert answer.review_state == "confirmed"
    assert answer.reviewed_at is not None


def test_sensitive_answer_never_silently_reused_as_reviewed(runtime: Runtime) -> None:
    """Reusing a confirmed sensitive vault entry on a NEW application still starts unreviewed."""
    seed_candidate_only(runtime)
    job_a = seed_job(runtime, title="Role A")
    job_b = seed_job(runtime, title="Role B")

    entry = runtime.applications.set_vault_answer(
        "candidate", "Do you require sponsorship?", "No", "sensitive"
    )
    runtime.applications.confirm_vault_answer(entry.vault_entry_id)

    app_a = runtime.applications.identify("candidate", job_a)
    answer_a = runtime.applications.attach_answer(
        app_a.application_id, "Do you require sponsorship?", "", "sensitive", reuse_from_vault=True
    )
    assert answer_a.vault_entry_id == entry.vault_entry_id
    assert answer_a.answer_text == "No"
    assert answer_a.review_state == "unreviewed"  # never silently reused as already-reviewed

    runtime.applications.review_answer(answer_a.answer_id)

    app_b = runtime.applications.identify("candidate", job_b)
    answer_b = runtime.applications.attach_answer(
        app_b.application_id, "Do you require sponsorship?", "", "sensitive", reuse_from_vault=True
    )
    # A second, unrelated application must not inherit the first application's review.
    assert answer_b.review_state == "unreviewed"


def test_review_answer_updates_linked_vault_entry(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)
    runtime.applications.set_vault_answer("candidate", "Veteran status?", "No", "sensitive")

    answer = runtime.applications.attach_answer(
        app.application_id, "Veteran status?", "", "sensitive"
    )
    assert answer.review_state == "unreviewed"

    reviewed = runtime.applications.review_answer(answer.answer_id)
    assert reviewed.review_state == "confirmed"

    vault_entries = runtime.applications.list_vault_answers("candidate")
    assert vault_entries[0].review_state == "confirmed"
    assert vault_entries[0].last_confirmed_at is not None


def test_answer_without_vault_entry_requires_explicit_classification(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_id = seed_job(runtime)
    app = runtime.applications.identify("candidate", job_id)

    with pytest.raises(ValueError):
        runtime.applications.attach_answer(
            app.application_id, "Totally new question never asked before", "answer"
        )


def test_application_answers_are_scoped_to_one_application(runtime: Runtime) -> None:
    seed_candidate_only(runtime)
    job_a = seed_job(runtime, title="Role A")
    job_b = seed_job(runtime, title="Role B")
    app_a = runtime.applications.identify("candidate", job_a)
    app_b = runtime.applications.identify("candidate", job_b)

    runtime.applications.attach_answer(app_a.application_id, "Why us?", "Answer A", "ordinary")
    runtime.applications.attach_answer(app_b.application_id, "Why us?", "Answer B", "ordinary")

    answers_a = runtime.applications.list_answers(app_a.application_id)
    answers_b = runtime.applications.list_answers(app_b.application_id)

    assert len(answers_a) == 1 and answers_a[0].answer_text == "Answer A"
    assert len(answers_b) == 1 and answers_b[0].answer_text == "Answer B"
