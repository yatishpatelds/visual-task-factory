"""single sign-on (OpenID Connect)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-08 22:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('sso_org_id', sa.Integer(), nullable=True))
    op.create_table(
        'sso_configs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('org_id', sa.Integer(), sa.ForeignKey('organizations.id'), nullable=False, unique=True),
        sa.Column('issuer', sa.String(500), nullable=False),
        sa.Column('client_id', sa.String(300), nullable=False),
        sa.Column('client_secret_encrypted', sa.Text(), nullable=False),
        sa.Column('domains', sa.JSON(), nullable=False),
        sa.Column('auto_join', sa.Boolean(), nullable=False),
        sa.Column('default_role', sa.String(20), nullable=False),
        sa.Column('required', sa.Boolean(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('sso_configs')
    with op.batch_alter_table('user_sessions', schema=None) as batch_op:
        batch_op.drop_column('sso_org_id')
