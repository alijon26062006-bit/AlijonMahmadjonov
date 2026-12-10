"""admin panel: roles, 2fa, audit, user events, bank transfers

Revision ID: 53f87f02953d
Revises: a135e09418cd
Create Date: 2026-12-10 14:36:35.749733
"""
from alembic import op
import sqlalchemy as sa


revision = '53f87f02953d'
down_revision = 'a135e09418cd'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('bank_accounts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('bank_name', sa.String(length=64), nullable=False),
    sa.Column('holder', sa.String(length=120), nullable=False),
    sa.Column('number', sa.String(length=64), nullable=False),
    sa.Column('details', sa.Text(), nullable=True),
    sa.Column('icon', sa.String(length=64), nullable=True),
    sa.Column('min_usd', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('max_usd', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('sort', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('audit_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=40), nullable=False),
    sa.Column('target_user_id', sa.Integer(), nullable=True),
    sa.Column('target', sa.String(length=64), nullable=True),
    sa.Column('details', sa.JSON(), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['target_user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_log_action'), 'audit_log', ['action'], unique=False)
    op.create_index(op.f('ix_audit_log_actor_id'), 'audit_log', ['actor_id'], unique=False)
    op.create_index('ix_audit_target_user', 'audit_log', ['target_user_id', 'id'], unique=False)
    op.create_table('user_events',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('details', sa.JSON(), nullable=True),
    sa.Column('ip', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_user_events_user', 'user_events', ['user_id', 'id'], unique=False)
    op.add_column('payments', sa.Column('bank_account_id', sa.Integer(), nullable=True))
    op.add_column('payments', sa.Column('receipt', sa.String(length=64), nullable=True))
    op.add_column('payments', sa.Column('receipt_hash', sa.String(length=64), nullable=True))
    op.add_column('payments', sa.Column('receipt_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('payments', sa.Column('reviewed_by', sa.Integer(), nullable=True))
    op.add_column('payments', sa.Column('review_note', sa.String(length=255), nullable=True))
    op.create_index(op.f('ix_payments_receipt_hash'), 'payments', ['receipt_hash'], unique=False)
    op.create_foreign_key('fk_payments_reviewed_by', 'payments', 'users', ['reviewed_by'], ['id'])
    op.create_foreign_key('fk_payments_bank_account', 'payments', 'bank_accounts', ['bank_account_id'], ['id'])
    op.add_column('users', sa.Column('totp_secret', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('totp_pending', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('totp_last_step', sa.Integer(), nullable=True))


def downgrade():
    op.drop_column('users', 'totp_last_step')
    op.drop_column('users', 'totp_pending')
    op.drop_column('users', 'totp_secret')
    op.drop_constraint('fk_payments_bank_account', 'payments', type_='foreignkey')
    op.drop_constraint('fk_payments_reviewed_by', 'payments', type_='foreignkey')
    op.drop_index(op.f('ix_payments_receipt_hash'), table_name='payments')
    op.drop_column('payments', 'review_note')
    op.drop_column('payments', 'reviewed_by')
    op.drop_column('payments', 'receipt_at')
    op.drop_column('payments', 'receipt_hash')
    op.drop_column('payments', 'receipt')
    op.drop_column('payments', 'bank_account_id')
    op.drop_index('ix_user_events_user', table_name='user_events')
    op.drop_table('user_events')
    op.drop_index('ix_audit_target_user', table_name='audit_log')
    op.drop_index(op.f('ix_audit_log_actor_id'), table_name='audit_log')
    op.drop_index(op.f('ix_audit_log_action'), table_name='audit_log')
    op.drop_table('audit_log')
    op.drop_table('bank_accounts')
