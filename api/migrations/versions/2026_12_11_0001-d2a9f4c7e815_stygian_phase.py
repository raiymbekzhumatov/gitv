"""Stygian Onslaught phases from alioth.wiki

Revision ID: d2a9f4c7e815
Revises: c5f1e8a2d47b
Create Date: 2026-12-11 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'd2a9f4c7e815'
down_revision: Union[str, Sequence[str], None] = 'c5f1e8a2d47b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'stygianphase',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('starts_on', sa.Date(), nullable=False),
        sa.Column('ends_on', sa.Date(), nullable=False),
        sa.Column('hp5', sa.Integer(), nullable=True),
        sa.Column('hp6', sa.Integer(), nullable=True),
        sa.Column('bosses', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('stygianphase')
