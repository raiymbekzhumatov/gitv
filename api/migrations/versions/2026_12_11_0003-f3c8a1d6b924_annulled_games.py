"""Games annulled by hand on the match page, and players removed from a tournament

Revision ID: f3c8a1d6b924
Revises: e7b3d1f9a2c6
Create Date: 2026-12-11 00:03:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'f3c8a1d6b924'
down_revision: Union[str, Sequence[str], None] = 'e7b3d1f9a2c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'annulledgame',
        sa.Column('draft_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('match_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('set_by', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['draft_id'], ['matchdraft.id'], ),
        sa.ForeignKeyConstraint(['match_id'], ['match.id'], ),
        sa.PrimaryKeyConstraint('draft_id'),
    )
    op.create_index(op.f('ix_annulledgame_match_id'), 'annulledgame', ['match_id'], unique=False)
    op.create_table(
        'removedplayer',
        sa.Column('tournament_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('player_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('set_by', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['tournament_id'], ['tournament.id'], ),
        sa.PrimaryKeyConstraint('tournament_id', 'player_id'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('removedplayer')
    op.drop_index(op.f('ix_annulledgame_match_id'), table_name='annulledgame')
    op.drop_table('annulledgame')
