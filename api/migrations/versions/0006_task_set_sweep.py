"""controlled difficulty sweeps

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-08 18:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('task_sets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('sweep', sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('task_sets', schema=None) as batch_op:
        batch_op.drop_column('sweep')
