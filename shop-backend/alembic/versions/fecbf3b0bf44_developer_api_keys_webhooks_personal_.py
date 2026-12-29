"""developer api: keys, webhooks, personal markup

Revision ID: fecbf3b0bf44
Revises: 4c521b5daf6f
Create Date: 2026-12-10 13:32:23.223290
"""
from alembic import op
import sqlalchemy as sa


revision = 'fecbf3b0bf44'
down_revision = '4c521b5daf6f'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('api_keys',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=64), nullable=False),
    sa.Column('prefix', sa.String(length=16), nullable=False),
    sa.Column('key_hash', sa.String(length=64), nullable=False),
    sa.Column('is_test', sa.Boolean(), nullable=False),
    sa.Column('ip_allowlist', sa.String(length=500), nullable=True),
    sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_ip', sa.String(length=64), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('key_hash')
    )
    op.create_index(op.f('ix_api_keys_user_id'), 'api_keys', ['user_id'], unique=False)
    op.create_table('webhook_deliveries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('order_id', sa.Integer(), nullable=True),
    sa.Column('event', sa.String(length=32), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('next_try_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_error', sa.String(length=255), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('order_id', 'event', name='uq_webhook_order_event')
    )
    op.create_index(op.f('ix_webhook_deliveries_user_id'), 'webhook_deliveries', ['user_id'], unique=False)
    op.create_index('ix_webhook_due', 'webhook_deliveries', ['status', 'next_try_at'], unique=False)
    op.add_column('orders', sa.Column('source', sa.String(length=8), server_default='web', nullable=False))
    op.add_column('orders', sa.Column('is_test', sa.Boolean(), server_default='0', nullable=False))
    op.add_column('orders', sa.Column('client_ref', sa.String(length=64), nullable=True))
    op.add_column('orders', sa.Column('client_body_hash', sa.String(length=64), nullable=True))
    op.create_unique_constraint('uq_order_client_ref', 'orders', ['user_id', 'is_test', 'client_ref'])
    op.add_column('users', sa.Column('api_enabled', sa.Boolean(), server_default='0', nullable=False))
    op.add_column('users', sa.Column('markup_percent', sa.Numeric(precision=7, scale=3), nullable=True))
    op.add_column('users', sa.Column('webhook_url', sa.String(length=500), nullable=True))
    op.add_column('users', sa.Column('webhook_secret', sa.String(length=80), nullable=True))


def downgrade():
    op.drop_column('users', 'webhook_secret')
    op.drop_column('users', 'webhook_url')
    op.drop_column('users', 'markup_percent')
    op.drop_column('users', 'api_enabled')
    op.drop_constraint('uq_order_client_ref', 'orders', type_='unique')
    op.drop_column('orders', 'client_body_hash')
    op.drop_column('orders', 'client_ref')
    op.drop_column('orders', 'is_test')
    op.drop_column('orders', 'source')
    op.drop_index('ix_webhook_due', table_name='webhook_deliveries')
    op.drop_index(op.f('ix_webhook_deliveries_user_id'), table_name='webhook_deliveries')
    op.drop_table('webhook_deliveries')
    op.drop_index(op.f('ix_api_keys_user_id'), table_name='api_keys')
    op.drop_table('api_keys')
