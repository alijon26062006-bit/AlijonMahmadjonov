"""Short running numbers: D-01 (order), P-01 (top-up), S-01 (support); old tickets get S-01, S-02 …

Orders and top-ups made before keep their old numbers (GM-…, PAY-…): customers may have them in chats.
New ones count from 01.

Revision ID: b7c1d2e3f4a5
Revises: 53f87f02953d
"""
import sqlalchemy as sa
from alembic import op

revision = "b7c1d2e3f4a5"
down_revision = "53f87f02953d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "counters",
        sa.Column("name", sa.String(length=8), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("tickets", sa.Column("public_id", sa.String(length=32), nullable=True))
    conn = op.get_bind()
    n = 0
    for (tid,) in conn.execute(sa.text("SELECT id FROM tickets ORDER BY created_at, id")).all():
        n += 1
        conn.execute(sa.text("UPDATE tickets SET public_id = :r WHERE id = :i"), {"r": f"S-{n:02d}", "i": tid})
    conn.execute(sa.text("INSERT INTO counters (name, value) VALUES ('D', 0), ('P', 0), ('S', :n), ('T', 0)"),
                 {"n": n})
    with op.batch_alter_table("tickets") as b:
        b.alter_column("public_id", existing_type=sa.String(length=32), nullable=False)
        b.create_unique_constraint("uq_tickets_public_id", ["public_id"])


def downgrade() -> None:
    with op.batch_alter_table("tickets") as b:
        b.drop_constraint("uq_tickets_public_id", type_="unique")
        b.drop_column("public_id")
    op.drop_table("counters")
