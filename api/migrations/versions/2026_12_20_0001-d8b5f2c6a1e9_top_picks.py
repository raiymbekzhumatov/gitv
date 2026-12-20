"""Members' predictions of a year's top players list

Revision ID: d8b5f2c6a1e9
Revises: c9d4e1a7b3f2
Create Date: 2026-12-20 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'd8b5f2c6a1e9'
down_revision: Union[str, Sequence[str], None] = 'c9d4e1a7b3f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'toppick',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('place', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('player_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('player_name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('year', 'place', 'user_id'),
    )
    op.create_index(op.f('ix_toppick_year'), 'toppick', ['year'], unique=False)
    op.create_index(op.f('ix_toppick_user_id'), 'toppick', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_toppick_user_id'), table_name='toppick')
    op.drop_index(op.f('ix_toppick_year'), table_name='toppick')
    op.drop_table('toppick')
