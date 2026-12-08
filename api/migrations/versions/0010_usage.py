"""usage per organisation and day

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-09 09:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'usage_daily',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('org_id', sa.Integer(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('metric', sa.String(40), nullable=False),
        sa.Column('quantity', sa.BigInteger(), nullable=False),
        sa.UniqueConstraint('org_id', 'day', 'metric', name='uq_usage_day_metric'),
    )
    op.create_index('ix_usage_daily_org_id', 'usage_daily', ['org_id'])
    sqlite = op.get_bind().dialect.name == "sqlite"

    def day(col: str) -> str:
        return f"date({col})" if sqlite else f"CAST({col} AS DATE)"

    # What happened before this table existed, from the runs and task sets
    # still stored, dated by the day each run or set was created.
    for metric, expr in (("model_requests", "COUNT(rr.id)"),
                         ("model_errors", "COUNT(rr.error)"),
                         ("input_tokens", "COALESCE(SUM(rr.input_tokens), 0)"),
                         ("output_tokens", "COALESCE(SUM(rr.output_tokens), 0)")):
        op.execute(f"""
            INSERT INTO usage_daily (org_id, day, metric, quantity)
            SELECT r.org_id, {day("r.created_at")}, '{metric}', {expr}
            FROM run_results rr JOIN runs r ON r.id = rr.run_id
            GROUP BY r.org_id, {day("r.created_at")}""")
    op.execute(f"""
        INSERT INTO usage_daily (org_id, day, metric, quantity)
        SELECT org_id, {day("created_at")}, 'tasks_checked', SUM(checked)
        FROM task_sets WHERE status = 'ready' GROUP BY org_id, {day("created_at")}""")
    op.execute("DELETE FROM usage_daily WHERE quantity = 0")


def downgrade() -> None:
    op.drop_index('ix_usage_daily_org_id', table_name='usage_daily')
    op.drop_table('usage_daily')
