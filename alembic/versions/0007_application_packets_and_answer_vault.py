"""P7: application packets, lifecycle events, and answer vault

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_APPLICATION_STATUSES = (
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
)
_CLASSIFICATIONS = ("ordinary", "personal", "sensitive", "highly_sensitive")


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("candidate_id", sa.String(64), nullable=False),
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("tailored_resume_id", sa.String(36), nullable=True),
        sa.Column(
            "status",
            sa.String(40),
            nullable=False,
            server_default="opportunity_identified",
        ),
        sa.Column("cover_letter_text", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("export_path", sa.Text(), nullable=True),
        sa.Column("outcome", sa.String(40), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"]),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.ForeignKeyConstraint(["tailored_resume_id"], ["tailored_resumes.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN (" + ",".join(f"'{s}'" for s in _APPLICATION_STATUSES) + ")",
            name="ck_applications_status",
        ),
    )
    op.create_index("ix_applications_candidate_id", "applications", ["candidate_id"])
    op.create_index("ix_applications_job_id", "applications", ["job_id"])
    op.create_index("ix_applications_status", "applications", ["status"])
    op.create_index(
        "ix_applications_candidate_job", "applications", ["candidate_id", "job_id"]
    )
    # Enforces at most one non-terminal application per candidate/job pair, closing a
    # race where two concurrent `identify()` calls could otherwise both see "no existing
    # row" and insert duplicates. SQLite partial unique index.
    op.create_index(
        "uq_applications_candidate_job_active",
        "applications",
        ["candidate_id", "job_id"],
        unique=True,
        sqlite_where=sa.text("status NOT IN ('outcome_recorded','candidate_rejected')"),
    )

    op.create_table(
        "application_status_events",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("old_status", sa.String(40), nullable=True),
        sa.Column("new_status", sa.String(40), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_application_status_events_application_id",
        "application_status_events",
        ["application_id"],
    )

    op.create_table(
        "answer_vault_entries",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("candidate_id", sa.String(64), nullable=False),
        sa.Column("question_key", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("classification", sa.String(20), nullable=False),
        sa.Column("source", sa.String(40), nullable=False, server_default="candidate_provided"),
        sa.Column("review_state", sa.String(20), nullable=False, server_default="unreviewed"),
        sa.Column("last_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "question_key", name="uq_vault_candidate_question"),
        sa.CheckConstraint(
            "classification IN (" + ",".join(f"'{c}'" for c in _CLASSIFICATIONS) + ")",
            name="ck_vault_classification",
        ),
    )
    op.create_index(
        "ix_answer_vault_entries_candidate_id", "answer_vault_entries", ["candidate_id"]
    )
    op.create_index(
        "ix_answer_vault_entries_question_key", "answer_vault_entries", ["question_key"]
    )

    op.create_table(
        "application_answers",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("vault_entry_id", sa.String(36), nullable=True),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("classification", sa.String(20), nullable=False),
        sa.Column("review_state", sa.String(20), nullable=False, server_default="unreviewed"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["vault_entry_id"], ["answer_vault_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "classification IN (" + ",".join(f"'{c}'" for c in _CLASSIFICATIONS) + ")",
            name="ck_app_answer_classification",
        ),
        sa.CheckConstraint(
            "review_state IN ('unreviewed','confirmed')",
            name="ck_app_answer_review_state",
        ),
    )
    op.create_index(
        "ix_application_answers_application_id", "application_answers", ["application_id"]
    )


def downgrade() -> None:
    op.drop_index(
        "uq_applications_candidate_job_active", table_name="applications"
    )
    op.drop_index("ix_application_answers_application_id", table_name="application_answers")
    op.drop_table("application_answers")
    op.drop_index("ix_answer_vault_entries_question_key", table_name="answer_vault_entries")
    op.drop_index("ix_answer_vault_entries_candidate_id", table_name="answer_vault_entries")
    op.drop_table("answer_vault_entries")
    op.drop_index(
        "ix_application_status_events_application_id",
        table_name="application_status_events",
    )
    op.drop_table("application_status_events")
    op.drop_index("ix_applications_candidate_job", table_name="applications")
    op.drop_index("ix_applications_status", table_name="applications")
    op.drop_index("ix_applications_job_id", table_name="applications")
    op.drop_index("ix_applications_candidate_id", table_name="applications")
    op.drop_table("applications")
