"""Bank transfers in somoni: the card's currency, and the sum + rate fixed on each invoice

Revision ID: c3d4e5f6a7b8
Revises: b7c1d2e3f4a5
"""
import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b7c1d2e3f4a5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("bank_accounts", sa.Column("currency", sa.String(length=3), nullable=False, server_default="TJS"))
    op.add_column("payments", sa.Column("amount_tjs", sa.Numeric(18, 2), nullable=True))
    op.add_column("payments", sa.Column("rate_tjs", sa.Numeric(18, 4), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "rate_tjs")
    op.drop_column("payments", "amount_tjs")
    op.drop_column("bank_accounts", "currency")
