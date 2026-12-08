"""worker heartbeats

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 10:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'worker_beats',
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('seen_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('name'),
    )
    op.create_index('ix_worker_beats_seen_at', 'worker_beats', ['seen_at'])


def downgrade() -> None:
    op.drop_index('ix_worker_beats_seen_at', table_name='worker_beats')
    op.drop_table('worker_beats')
