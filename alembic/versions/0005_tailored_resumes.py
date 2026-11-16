"""tailored resumes

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resume_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("path_key", sa.String(512), nullable=False),
        sa.Column("template_hash", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "tailored_resumes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("candidate_id", sa.String(64), sa.ForeignKey("candidates.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column(
            "profile_version_id",
            sa.String(36),
            sa.ForeignKey("profile_versions.id"),
            nullable=False,
        ),
        sa.Column("template_id", sa.String(36), sa.ForeignKey("resume_templates.id")),
        sa.Column("engine_version", sa.String(64), nullable=False),
        sa.Column("content_snapshot", sa.JSON(), nullable=False),
        sa.Column("source_tex", sa.Text()),
        sa.Column("source_tex_hash", sa.String(64)),
        sa.Column("compilation_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("compilation_log", sa.Text()),
        sa.Column("pdf_path", sa.Text()),
        sa.Column("validation_result", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("change_report", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column(
            "approval_status", sa.String(32), nullable=False, server_default="pending_review"
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "candidate_id",
            "job_id",
            "profile_version_id",
            "engine_version",
            name="uq_tailored_resume_identity",
        ),
    )
    op.create_index("ix_tailored_resumes_candidate_id", "tailored_resumes", ["candidate_id"])
    op.create_index("ix_tailored_resumes_job_id", "tailored_resumes", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_tailored_resumes_job_id", table_name="tailored_resumes")
    op.drop_index("ix_tailored_resumes_candidate_id", table_name="tailored_resumes")
    op.drop_table("tailored_resumes")
    op.drop_table("resume_templates")
