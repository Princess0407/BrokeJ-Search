"""P4: LLM provider consent, attribution, and embedding cache

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_provider_consent",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("disclosure_acknowledged_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", name="uq_llm_provider_consent_provider"),
    )
    op.create_index(
        "ix_llm_provider_consent_provider", "llm_provider_consent", ["provider"]
    )

    op.create_table(
        "llm_attribution",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("subject_type", sa.String(80), nullable=False),
        sa.Column("subject_id", sa.String(80), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("task_type", sa.String(40), nullable=False),
        sa.Column("privacy_class", sa.String(20), nullable=False),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("cached", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("usage_prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("usage_completion_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_llm_attribution_subject_type", "llm_attribution", ["subject_type"])
    op.create_index("ix_llm_attribution_subject_id", "llm_attribution", ["subject_id"])

    op.create_table(
        "embedding_indexes",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("subject_type", sa.String(80), nullable=False),
        sa.Column("subject_id", sa.String(80), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column("vector_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "subject_type", "subject_id", name="uq_embedding_indexes_subject"
        ),
    )
    op.create_index("ix_embedding_indexes_subject_type", "embedding_indexes", ["subject_type"])
    op.create_index("ix_embedding_indexes_subject_id", "embedding_indexes", ["subject_id"])


def downgrade() -> None:
    op.drop_index("ix_embedding_indexes_subject_id", table_name="embedding_indexes")
    op.drop_index("ix_embedding_indexes_subject_type", table_name="embedding_indexes")
    op.drop_table("embedding_indexes")
    op.drop_index("ix_llm_attribution_subject_id", table_name="llm_attribution")
    op.drop_index("ix_llm_attribution_subject_type", table_name="llm_attribution")
    op.drop_table("llm_attribution")
    op.drop_index("ix_llm_provider_consent_provider", table_name="llm_provider_consent")
    op.drop_table("llm_provider_consent")
