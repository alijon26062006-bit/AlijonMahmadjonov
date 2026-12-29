"""api access open to all by default

Revision ID: a135e09418cd
Revises: 26c728a70f6d
Create Date: 2026-12-10 14:27:15.933634
"""
from alembic import op
import sqlalchemy as sa


revision = 'a135e09418cd'
down_revision = '26c728a70f6d'
branch_labels = None
depends_on = None


def upgrade():
    # API is open to every client by default; per-client False now means "switched off by the admin"
    with op.batch_alter_table("users") as b:
        b.alter_column("api_enabled", existing_type=sa.Boolean(), nullable=True, server_default=None)
    # until now False only meant "not approved yet" — those clients now follow the shop-wide mode
    op.execute("UPDATE users SET api_enabled = NULL WHERE api_enabled = false")


def downgrade():
    op.execute("UPDATE users SET api_enabled = false WHERE api_enabled IS NULL")
    with op.batch_alter_table("users") as b:
        b.alter_column("api_enabled", existing_type=sa.Boolean(), nullable=False, server_default="0")
