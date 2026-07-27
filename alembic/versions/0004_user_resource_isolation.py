"""add owner scope to user-created resources"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0004_user_resource_isolation"
down_revision = "0003_role_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep legacy rows nullable. They are intentionally hidden by the API until an
    # administrator assigns ownership through an explicit migration process.
    op.add_column("data_sources", sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("cleaning_tasks", sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("rule_versions", sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True))

    op.create_index("ix_data_sources_owner_created", "data_sources", ["owner_user_id", "created_at"])
    op.create_index("ix_cleaning_tasks_owner_created", "cleaning_tasks", ["owner_user_id", "created_at"])

    op.drop_index("ix_rule_versions_name_version", table_name="rule_versions")
    op.create_index(
        "ix_rule_versions_owner_name_version",
        "rule_versions",
        ["owner_user_id", "rule_name", "version"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_rule_versions_owner_name_version", table_name="rule_versions")
    op.create_index(
        "ix_rule_versions_name_version",
        "rule_versions",
        ["rule_name", "version"],
        unique=True,
    )

    op.drop_index("ix_cleaning_tasks_owner_created", table_name="cleaning_tasks")
    op.drop_index("ix_data_sources_owner_created", table_name="data_sources")

    op.drop_column("rule_versions", "owner_user_id")
    op.drop_column("cleaning_tasks", "owner_user_id")
    op.drop_column("data_sources", "owner_user_id")
