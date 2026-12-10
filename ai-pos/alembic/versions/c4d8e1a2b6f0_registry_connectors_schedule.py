"""Registry, connector runs, and schedule keys.

Revision ID: c4d8e1a2b6f0
Revises: b7e2c0a1d4f5
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4d8e1a2b6f0"
down_revision: str | None = "b7e2c0a1d4f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ventures", sa.Column("slug", sa.String(length=120), nullable=True))
    op.add_column(
        "ventures",
        sa.Column("cadence", sa.String(length=16), nullable=False, server_default="off"),
    )
    op.add_column("ventures", sa.Column("llm_cost_cap_usd", sa.Numeric(20, 6), nullable=True))
    op.add_column(
        "ventures",
        sa.Column(
            "connector_config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "ventures",
        sa.Column(
            "discovery",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.alter_column("ventures", "bucket", existing_type=sa.String(length=32), nullable=True)
    op.create_index("ix_ventures_slug", "ventures", ["slug"], unique=True)
    op.create_table(
        "connector_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("venture_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("connector", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("fact_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["venture_id"], ["ventures.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_connector_runs_venture_id", "connector_runs", ["venture_id"])
    op.create_table(
        "schedule_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("venture_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("loop_name", sa.String(length=32), nullable=False),
        sa.Column("period_key", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["venture_id"], ["ventures.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("venture_id", "loop_name", "period_key", name="uq_schedule_period"),
    )
    op.create_index("ix_schedule_runs_venture_id", "schedule_runs", ["venture_id"])


def downgrade() -> None:
    op.drop_index("ix_schedule_runs_venture_id", table_name="schedule_runs")
    op.drop_table("schedule_runs")
    op.drop_index("ix_connector_runs_venture_id", table_name="connector_runs")
    op.drop_table("connector_runs")
    op.drop_index("ix_ventures_slug", table_name="ventures")
    op.alter_column("ventures", "bucket", existing_type=sa.String(length=32), nullable=False)
    op.drop_column("ventures", "discovery")
    op.drop_column("ventures", "connector_config")
    op.drop_column("ventures", "llm_cost_cap_usd")
    op.drop_column("ventures", "cadence")
    op.drop_column("ventures", "slug")
