"""Add organization ownership to existing tenant data.

Revision ID: 20261126_0001
Revises:
"""

from datetime import datetime, timezone
from alembic import op
import sqlalchemy as sa


revision = "20261126_0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "users",
    "documents",
    "ai_configurations",
    "conversations",
    "audit_logs",
)


def _ensure_default_organization(connection):
    org_id = connection.execute(
        sa.text("SELECT id FROM organizations WHERE slug = 'default'")
    ).scalar()
    if org_id is None:
        now = datetime.now(timezone.utc)
        connection.execute(
            sa.text(
                "INSERT INTO organizations (name, slug, is_active, created_at, updated_at) "
                "VALUES (:name, :slug, :is_active, :created_at, :updated_at)"
            ),
            {
                "name": "Default Organization",
                "slug": "default",
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            },
        )
        org_id = connection.execute(
            sa.text("SELECT id FROM organizations WHERE slug = 'default'")
        ).scalar()
    return org_id


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "organizations" not in inspector.get_table_names():
        op.create_table(
            "organizations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("slug", sa.String(length=100), nullable=False),
            sa.Column("logo_url", sa.String(length=500), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)

    org_id = _ensure_default_organization(bind)
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    for table in TENANT_TABLES:
        if table not in tables:
            continue

        columns = {column["name"] for column in inspector.get_columns(table)}
        if "organization_id" not in columns:
            op.add_column(
                table,
                sa.Column("organization_id", sa.Integer(), nullable=True),
            )

        foreign_keys = sa.inspect(bind).get_foreign_keys(table)
        if bind.dialect.name != "sqlite" and not any(
            fk.get("referred_table") == "organizations"
            and fk.get("constrained_columns") == ["organization_id"]
            for fk in foreign_keys
        ):
            op.create_foreign_key(
                f"fk_{table}_organization_id_organizations",
                table,
                "organizations",
                ["organization_id"],
                ["id"],
                ondelete="SET NULL" if table == "audit_logs" else "RESTRICT",
            )

        index_name = f"ix_{table}_organization_id"
        indexes = {index["name"] for index in sa.inspect(bind).get_indexes(table)}
        if index_name not in indexes:
            op.create_index(index_name, table, ["organization_id"])

        bind.execute(
            sa.text(f"UPDATE {table} SET organization_id = :org_id WHERE organization_id IS NULL"),
            {"org_id": org_id},
        )


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in reversed(TENANT_TABLES):
        if table not in tables:
            continue
        indexes = {index["name"] for index in sa.inspect(bind).get_indexes(table)}
        index_name = f"ix_{table}_organization_id"
        if index_name in indexes:
            op.drop_index(index_name, table_name=table)
        columns = {column["name"] for column in sa.inspect(bind).get_columns(table)}
        if "organization_id" in columns:
            op.drop_column(table, "organization_id")

    if "organizations" in tables:
        op.drop_index("ix_organizations_slug", table_name="organizations")
        op.drop_table("organizations")
