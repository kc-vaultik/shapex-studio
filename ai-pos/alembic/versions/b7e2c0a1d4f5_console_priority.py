"""Add operator priority on ventures.

Revision ID: b7e2c0a1d4f5
Revises: dc54a1334184
Create Date: 2026-12-06 21:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e2c0a1d4f5"
down_revision: str | None = "dc54a1334184"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ventures",
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("ventures", "priority")
