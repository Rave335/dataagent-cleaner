"""role permissions"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import uuid

revision = "0003_role_permissions"
down_revision = "0002_auth_and_audit"
branch_labels = None
depends_on = None


PERMISSIONS = [
    "cleaning:read",
    "cleaning:execute",
    "data_sources:read",
    "data_sources:write",
    "monitor:read",
    "monitor:manage",
    "rules:read",
    "rules:manage",
]

DEFAULT_IDS = {
    "admin": "00000000-0000-0000-0000-000000000101",
    "operator": "00000000-0000-0000-0000-000000000102",
    "viewer": "00000000-0000-0000-0000-000000000103",
}

ROLE_PERMISSIONS = {
    "admin": PERMISSIONS,
    "operator": [
        "cleaning:read",
        "cleaning:execute",
        "data_sources:read",
        "data_sources:write",
        "monitor:read",
        "monitor:manage",
        "rules:read",
    ],
    "viewer": [
        "cleaning:read",
        "data_sources:read",
        "monitor:read",
        "rules:read",
    ],
}


def upgrade() -> None:
    op.create_table(
        "role_permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("permission", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("role_id", "permission", name="uq_role_permissions_role_permission"),
    )
    op.create_index("ix_role_permissions_role_id", "role_permissions", ["role_id"])
    op.create_index("ix_role_permissions_permission", "role_permissions", ["permission"])

    bind = op.get_bind()
    roles = sa.table("roles", sa.column("id", postgresql.UUID(as_uuid=True)), sa.column("name", sa.String()))
    role_rows = bind.execute(sa.select(roles.c.id, roles.c.name)).fetchall()
    for role_id, role_name in role_rows:
        permissions = ROLE_PERMISSIONS.get(str(role_name).lower(), [])
        for index, permission in enumerate(permissions):
            permission_id = DEFAULT_IDS.get(str(role_name).lower()) if index == 0 else None
            if permission_id is None:
                permission_id = str(uuid.uuid4())
            bind.execute(
                sa.text(
                    "INSERT INTO role_permissions (id, role_id, permission) VALUES (:id, :role_id, :permission)"
                ),
                {"id": permission_id, "role_id": role_id, "permission": permission},
            )


def downgrade() -> None:
    op.drop_index("ix_role_permissions_permission", table_name="role_permissions")
    op.drop_index("ix_role_permissions_role_id", table_name="role_permissions")
    op.drop_table("role_permissions")
