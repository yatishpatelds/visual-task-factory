"""repeated asks and run temperature

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08 12:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('runs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('repeats', sa.Integer(), server_default='1', nullable=False))
        batch_op.add_column(sa.Column('temperature', sa.Float(), nullable=True))
    # Runs so far sent temperature 0 wherever the model accepted it.
    op.execute("UPDATE runs SET temperature = 0")
    with op.batch_alter_table('run_results', schema=None) as batch_op:
        batch_op.add_column(sa.Column('attempt', sa.Integer(), server_default='0', nullable=False))
        batch_op.drop_constraint('uq_result_per_task_and_model', type_='unique')
        batch_op.create_unique_constraint(
            'uq_result_per_ask', ['run_id', 'connection_id', 'family', 'task_index', 'attempt'])


def downgrade() -> None:
    with op.batch_alter_table('run_results', schema=None) as batch_op:
        batch_op.drop_constraint('uq_result_per_ask', type_='unique')
        batch_op.create_unique_constraint(
            'uq_result_per_task_and_model', ['run_id', 'connection_id', 'family', 'task_index'])
        batch_op.drop_column('attempt')
    with op.batch_alter_table('runs', schema=None) as batch_op:
        batch_op.drop_column('temperature')
        batch_op.drop_column('repeats')
