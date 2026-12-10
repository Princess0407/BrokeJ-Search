"""P5: link tailored_resumes to derivation_records (P3 provenance integration)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tailored_resumes") as batch_op:
        batch_op.add_column(
            sa.Column("derivation_record_id", sa.String(36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_tailored_resumes_derivation_record",
            "derivation_records",
            ["derivation_record_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("tailored_resumes") as batch_op:
        batch_op.drop_constraint("fk_tailored_resumes_derivation_record", type_="foreignkey")
        batch_op.drop_column("derivation_record_id")
