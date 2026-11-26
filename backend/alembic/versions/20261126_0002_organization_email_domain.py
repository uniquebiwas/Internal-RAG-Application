"""Add an optional email domain to organizations.

Revision ID: 20261126_0002
Revises: 20261126_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261126_0002"
down_revision = "20261126_0001"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("organizations")}
    if "email_domain" not in columns:
        op.add_column("organizations", sa.Column("email_domain", sa.String(length=253), nullable=True))


def downgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("organizations")}
    if "email_domain" in columns:
        op.drop_column("organizations", "email_domain")
