"""payments: pay_to, incoming transfers

Revision ID: 4c521b5daf6f
Revises: 705b036c4d42
Create Date: 2026-12-10 12:42:51.465334
"""
from alembic import op
import sqlalchemy as sa


revision = '4c521b5daf6f'
down_revision = '705b036c4d42'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('incoming_transfers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('method', sa.String(length=16), nullable=False),
    sa.Column('tx_id', sa.String(length=128), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('from_address', sa.String(length=128), nullable=True),
    sa.Column('happened_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('payment_id', sa.Integer(), nullable=True),
    sa.Column('note', sa.String(length=255), nullable=True),
    sa.Column('raw', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tx_id')
    )
    op.create_index(op.f('ix_incoming_transfers_method'), 'incoming_transfers', ['method'], unique=False)
    op.create_index(op.f('ix_incoming_transfers_status'), 'incoming_transfers', ['status'], unique=False)
    op.add_column('payments', sa.Column('pay_to', sa.String(length=128), nullable=False, server_default=''))
    op.add_column('payments', sa.Column('credited', sa.Numeric(precision=18, scale=4), nullable=True))
    op.add_column('payments', sa.Column('source', sa.String(length=16), nullable=True))
    op.add_column('payments', sa.Column('note', sa.String(length=255), nullable=True))


def downgrade():
    op.drop_column('payments', 'note')
    op.drop_column('payments', 'source')
    op.drop_column('payments', 'credited')
    op.drop_column('payments', 'pay_to')
    op.drop_index(op.f('ix_incoming_transfers_status'), table_name='incoming_transfers')
    op.drop_index(op.f('ix_incoming_transfers_method'), table_name='incoming_transfers')
    op.drop_table('incoming_transfers')
