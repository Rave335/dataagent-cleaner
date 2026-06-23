"""initial schema"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


task_status = sa.Enum("pending", "running", "paused", "success", "failed", "rollback", name="task_status")
data_source_type = sa.Enum("csv", "excel", "parquet", "database", "api", "lake", name="data_source_type")


def upgrade() -> None:
    bind = op.get_bind()
    task_status.create(bind, checkfirst=True)
    data_source_type.create(bind, checkfirst=True)

    op.create_table(
        "data_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("source_type", data_source_type, nullable=False),
        sa.Column("connection_info", sa.JSON(), nullable=False),
        sa.Column("schema_info", sa.JSON(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_data_sources_name", "data_sources", ["name"])
    op.create_index("ix_data_sources_type", "data_sources", ["source_type"])

    op.create_table(
        "cleaning_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("data_source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_name", sa.String(length=256), nullable=False),
        sa.Column("status", task_status, nullable=False, server_default="pending"),
        sa.Column("celery_task_id", sa.String(length=256), nullable=True),
        sa.Column("input_config", sa.JSON(), nullable=True),
        sa.Column("rule_overrides", sa.JSON(), nullable=True),
        sa.Column("agent_topology", sa.JSON(), nullable=True),
        sa.Column("total_rows", sa.Integer(), nullable=True),
        sa.Column("cleaned_rows", sa.Integer(), nullable=True),
        sa.Column("error_rows", sa.Integer(), nullable=True),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_cleaning_tasks_status", "cleaning_tasks", ["status"])
    op.create_index("ix_cleaning_tasks_source", "cleaning_tasks", ["data_source_id"])
    op.create_index("ix_cleaning_tasks_created", "cleaning_tasks", ["created_at"])

    op.create_table(
        "quality_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=False),
        sa.Column("completeness_score", sa.Float(), nullable=True),
        sa.Column("consistency_score", sa.Float(), nullable=True),
        sa.Column("accuracy_score", sa.Float(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("rollback_recommended", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["task_id"], ["cleaning_tasks.id"], ondelete="CASCADE"),
    )

    op.create_table(
        "execution_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", sa.String(length=128), nullable=False),
        sa.Column("node_name", sa.String(length=256), nullable=True),
        sa.Column("input_summary", sa.JSON(), nullable=True),
        sa.Column("output_summary", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("token_usage", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["task_id"], ["cleaning_tasks.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_execution_logs_task", "execution_logs", ["task_id"])
    op.create_index("ix_execution_logs_agent", "execution_logs", ["agent_name"])

    op.create_table(
        "rule_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("rule_name", sa.String(length=256), nullable=False),
        sa.Column("rule_type", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False, server_default="manual"),
        sa.Column("evolved_from", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_rule_versions_name", "rule_versions", ["rule_name"])
    op.create_index("ix_rule_versions_active", "rule_versions", ["is_active"])
    op.create_index("ix_rule_versions_name_version", "rule_versions", ["rule_name", "version"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_rule_versions_name_version", table_name="rule_versions")
    op.drop_index("ix_rule_versions_active", table_name="rule_versions")
    op.drop_index("ix_rule_versions_name", table_name="rule_versions")
    op.drop_table("rule_versions")

    op.drop_index("ix_execution_logs_agent", table_name="execution_logs")
    op.drop_index("ix_execution_logs_task", table_name="execution_logs")
    op.drop_table("execution_logs")

    op.drop_table("quality_reports")

    op.drop_index("ix_cleaning_tasks_created", table_name="cleaning_tasks")
    op.drop_index("ix_cleaning_tasks_source", table_name="cleaning_tasks")
    op.drop_index("ix_cleaning_tasks_status", table_name="cleaning_tasks")
    op.drop_table("cleaning_tasks")

    op.drop_index("ix_data_sources_type", table_name="data_sources")
    op.drop_index("ix_data_sources_name", table_name="data_sources")
    op.drop_table("data_sources")

    bind = op.get_bind()
    data_source_type.drop(bind, checkfirst=True)
    task_status.drop(bind, checkfirst=True)
