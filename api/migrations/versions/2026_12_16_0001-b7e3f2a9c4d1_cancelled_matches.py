"""Whole matches cancelled by hand as never played

Revision ID: b7e3f2a9c4d1
Revises: a4d2c8e6f1b3
Create Date: 2026-12-16 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'b7e3f2a9c4d1'
down_revision: Union[str, Sequence[str], None] = 'a4d2c8e6f1b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'cancelledmatch',
        sa.Column('match_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('tournament_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('set_by', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('match_id'),
    )
    op.create_index(op.f('ix_cancelledmatch_tournament_id'), 'cancelledmatch', ['tournament_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_cancelledmatch_tournament_id'), table_name='cancelledmatch')
    op.drop_table('cancelledmatch')
