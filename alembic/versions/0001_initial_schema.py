"""initial schema"""

from alembic import op


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Enum types
    op.execute("CREATE TYPE task_status AS ENUM ('pending', 'running', 'paused', 'success', 'failed', 'rollback')")
    op.execute("CREATE TYPE data_source_type AS ENUM ('csv', 'excel', 'parquet', 'database', 'api', 'lake')")

    # data_sources
    op.execute("""
        CREATE TABLE data_sources (
            id UUID PRIMARY KEY,
            name VARCHAR(256) NOT NULL,
            source_type data_source_type NOT NULL,
            connection_info JSONB NOT NULL,
            schema_info JSONB,
            description TEXT,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX ix_data_sources_name ON data_sources (name)")
    op.execute("CREATE INDEX ix_data_sources_type ON data_sources (source_type)")

    # cleaning_tasks
    op.execute("""
        CREATE TABLE cleaning_tasks (
            id UUID PRIMARY KEY,
            data_source_id UUID NOT NULL REFERENCES data_sources(id) ON DELETE CASCADE,
            workflow_name VARCHAR(256) NOT NULL,
            status task_status NOT NULL DEFAULT 'pending',
            celery_task_id VARCHAR(256),
            input_config JSONB,
            rule_overrides JSONB,
            agent_topology JSONB,
            total_rows INTEGER,
            cleaned_rows INTEGER,
            error_rows INTEGER,
            quality_score FLOAT,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX ix_cleaning_tasks_status ON cleaning_tasks (status)")
    op.execute("CREATE INDEX ix_cleaning_tasks_source ON cleaning_tasks (data_source_id)")
    op.execute("CREATE INDEX ix_cleaning_tasks_created ON cleaning_tasks (created_at)")

    # quality_reports
    op.execute("""
        CREATE TABLE quality_reports (
            id UUID PRIMARY KEY,
            task_id UUID NOT NULL REFERENCES cleaning_tasks(id) ON DELETE CASCADE,
            overall_score FLOAT NOT NULL,
            completeness_score FLOAT,
            consistency_score FLOAT,
            accuracy_score FLOAT,
            details JSONB,
            rollback_recommended BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """)

    # execution_logs
    op.execute("""
        CREATE TABLE execution_logs (
            id UUID PRIMARY KEY,
            task_id UUID NOT NULL REFERENCES cleaning_tasks(id) ON DELETE CASCADE,
            agent_name VARCHAR(128) NOT NULL,
            node_name VARCHAR(256),
            input_summary JSONB,
            output_summary JSONB,
            error_message TEXT,
            token_usage INTEGER,
            duration_ms INTEGER,
            created_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX ix_execution_logs_task ON execution_logs (task_id)")
    op.execute("CREATE INDEX ix_execution_logs_agent ON execution_logs (agent_name)")

    # rule_versions
    op.execute("""
        CREATE TABLE rule_versions (
            id UUID PRIMARY KEY,
            rule_name VARCHAR(256) NOT NULL,
            rule_type VARCHAR(64) NOT NULL,
            version INTEGER NOT NULL,
            definition JSONB NOT NULL,
            source VARCHAR(64) NOT NULL DEFAULT 'manual',
            evolved_from UUID,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX ix_rule_versions_name ON rule_versions (rule_name)")
    op.execute("CREATE INDEX ix_rule_versions_active ON rule_versions (is_active)")
    op.execute("CREATE UNIQUE INDEX ix_rule_versions_name_version ON rule_versions (rule_name, version)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_rule_versions_name_version")
    op.execute("DROP INDEX IF EXISTS ix_rule_versions_active")
    op.execute("DROP INDEX IF EXISTS ix_rule_versions_name")
    op.execute("DROP TABLE IF EXISTS rule_versions")

    op.execute("DROP INDEX IF EXISTS ix_execution_logs_agent")
    op.execute("DROP INDEX IF EXISTS ix_execution_logs_task")
    op.execute("DROP TABLE IF EXISTS execution_logs")

    op.execute("DROP TABLE IF EXISTS quality_reports")

    op.execute("DROP INDEX IF EXISTS ix_cleaning_tasks_created")
    op.execute("DROP INDEX IF EXISTS ix_cleaning_tasks_source")
    op.execute("DROP INDEX IF EXISTS ix_cleaning_tasks_status")
    op.execute("DROP TABLE IF EXISTS cleaning_tasks")

    op.execute("DROP INDEX IF EXISTS ix_data_sources_type")
    op.execute("DROP INDEX IF EXISTS ix_data_sources_name")
    op.execute("DROP TABLE IF EXISTS data_sources")

    op.execute("DROP TYPE IF EXISTS data_source_type")
    op.execute("DROP TYPE IF EXISTS task_status")
