"""Discord usernames of the draft site's players, and the tournament player a GITV account is

Revision ID: e7b3d1f9a2c6
Revises: d2a9f4c7e815
Create Date: 2026-12-11 00:02:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'e7b3d1f9a2c6'
down_revision: Union[str, Sequence[str], None] = 'd2a9f4c7e815'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'discordname',
        sa.Column('user_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column('checked_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('user_id'),
    )
    op.create_index(op.f('ix_discordname_name'), 'discordname', ['name'], unique=False)
    with op.batch_alter_table('user') as batch_op:
        batch_op.add_column(sa.Column('discord_confirmed_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('player_id', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
        batch_op.create_index(batch_op.f('ix_user_player_id'), ['player_id'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('user') as batch_op:
        batch_op.drop_index(batch_op.f('ix_user_player_id'))
        batch_op.drop_column('player_id')
        batch_op.drop_column('discord_confirmed_at')
    op.drop_index(op.f('ix_discordname_name'), table_name='discordname')
    op.drop_table('discordname')
