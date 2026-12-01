"""P3 provenance: source snapshots and derivation records

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_source_appearance_snapshots",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("appearance_id", sa.String(36), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["appearance_id"], ["job_source_appearances.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_job_source_appearance_snapshots_appearance_id",
        "job_source_appearance_snapshots",
        ["appearance_id"],
    )
    op.create_index(
        "ix_job_source_appearance_snapshots_payload_sha256",
        "job_source_appearance_snapshots",
        ["payload_sha256"],
    )

    op.create_table(
        "job_description_snapshots",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("normalization_version", sa.String(64), nullable=False),
        sa.Column("source_appearance_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.ForeignKeyConstraint(
            ["source_appearance_id"], ["job_source_appearance_snapshots.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "content_hash", name="uq_jds_job_content"),
    )
    op.create_index("ix_job_description_snapshots_job_id", "job_description_snapshots", ["job_id"])
    op.create_index(
        "ix_job_description_snapshots_content_hash", "job_description_snapshots", ["content_hash"]
    )

    op.create_table(
        "requirement_source_snapshots",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("job_id", sa.String(36), nullable=False),
        sa.Column("job_description_snapshot_id", sa.String(36), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("source_json", sa.Text(), nullable=False),
        sa.Column("serialization_version", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.ForeignKeyConstraint(
            ["job_description_snapshot_id"], ["job_description_snapshots.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "source_hash", name="uq_rss_job_source"),
    )
    op.create_index(
        "ix_requirement_source_snapshots_job_id", "requirement_source_snapshots", ["job_id"]
    )
    op.create_index(
        "ix_requirement_source_snapshots_source_hash",
        "requirement_source_snapshots",
        ["source_hash"],
    )

    op.create_table(
        "derivation_records",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("engine_version", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=True),
        sa.Column("embedding_model_version", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "derivation_inputs",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("derivation_record_id", sa.String(36), nullable=False),
        sa.Column("profile_version_id", sa.String(36), nullable=True),
        sa.Column("preference_version_id", sa.String(36), nullable=True),
        sa.Column("requirement_source_snapshot_id", sa.String(36), nullable=True),
        sa.Column("job_description_snapshot_id", sa.String(36), nullable=True),
        sa.Column("template_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["derivation_record_id"], ["derivation_records.id"]),
        sa.ForeignKeyConstraint(["profile_version_id"], ["profile_versions.id"]),
        sa.ForeignKeyConstraint(["preference_version_id"], ["preference_versions.id"]),
        sa.ForeignKeyConstraint(
            ["requirement_source_snapshot_id"], ["requirement_source_snapshots.id"]
        ),
        sa.ForeignKeyConstraint(
            ["job_description_snapshot_id"], ["job_description_snapshots.id"]
        ),
        sa.ForeignKeyConstraint(["template_id"], ["resume_templates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_derivation_inputs_derivation_record_id",
        "derivation_inputs",
        ["derivation_record_id"],
    )

    # Additive nullable columns on qualification_assessments (pre-P3 rows get NULL — valid).
    # batch_alter_table recreates the table, so FK constraints are included in the DDL.
    # SQLite does not enforce them at runtime without PRAGMA foreign_keys = ON (per-connection).
    with op.batch_alter_table("qualification_assessments") as batch_op:
        batch_op.add_column(
            sa.Column("requirement_source_snapshot_id", sa.String(36), nullable=True)
        )
        batch_op.add_column(
            sa.Column("derivation_record_id", sa.String(36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_qa_requirement_source_snapshot",
            "requirement_source_snapshots",
            ["requirement_source_snapshot_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_qa_derivation_record",
            "derivation_records",
            ["derivation_record_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("qualification_assessments") as batch_op:
        batch_op.drop_constraint("fk_qa_derivation_record", type_="foreignkey")
        batch_op.drop_constraint("fk_qa_requirement_source_snapshot", type_="foreignkey")
        batch_op.drop_column("derivation_record_id")
        batch_op.drop_column("requirement_source_snapshot_id")

    op.drop_index("ix_derivation_inputs_derivation_record_id", table_name="derivation_inputs")
    op.drop_table("derivation_inputs")
    op.drop_table("derivation_records")
    op.drop_index(
        "ix_requirement_source_snapshots_source_hash", table_name="requirement_source_snapshots"
    )
    op.drop_index(
        "ix_requirement_source_snapshots_job_id", table_name="requirement_source_snapshots"
    )
    op.drop_table("requirement_source_snapshots")
    op.drop_index(
        "ix_job_description_snapshots_content_hash", table_name="job_description_snapshots"
    )
    op.drop_index("ix_job_description_snapshots_job_id", table_name="job_description_snapshots")
    op.drop_table("job_description_snapshots")
    op.drop_index(
        "ix_job_source_appearance_snapshots_payload_sha256",
        table_name="job_source_appearance_snapshots",
    )
    op.drop_index(
        "ix_job_source_appearance_snapshots_appearance_id",
        table_name="job_source_appearance_snapshots",
    )
    op.drop_table("job_source_appearance_snapshots")
