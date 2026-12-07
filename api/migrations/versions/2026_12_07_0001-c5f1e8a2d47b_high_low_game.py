"""the High Low mini game's attempts

Revision ID: c5f1e8a2d47b
Revises: b4e7c2d9a613
Create Date: 2026-12-07 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'c5f1e8a2d47b'
down_revision: Union[str, Sequence[str], None] = 'b4e7c2d9a613'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'highlowgame',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('attempt', sa.Integer(), nullable=False),
        sa.Column('seed', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('score', sa.Integer(), nullable=False),
        sa.Column('lives', sa.Integer(), nullable=False),
        sa.Column('round_no', sa.Integer(), nullable=False),
        sa.Column('champion_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('challenger_id', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column('stat', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column('used', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('deadline', sa.DateTime(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_highlowgame_user_id'), 'highlowgame', ['user_id'], unique=False)
    op.create_index(op.f('ix_highlowgame_day'), 'highlowgame', ['day'], unique=False)
    op.create_index(op.f('ix_highlowgame_finished_at'), 'highlowgame', ['finished_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_highlowgame_finished_at'), table_name='highlowgame')
    op.drop_index(op.f('ix_highlowgame_day'), table_name='highlowgame')
    op.drop_index(op.f('ix_highlowgame_user_id'), table_name='highlowgame')
    op.drop_table('highlowgame')
