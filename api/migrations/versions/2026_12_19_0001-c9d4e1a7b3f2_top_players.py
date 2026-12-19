"""A year's top players list and its places

Revision ID: c9d4e1a7b3f2
Revises: b7e3f2a9c4d1
Create Date: 2026-12-19 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'c9d4e1a7b3f2'
down_revision: Union[str, Sequence[str], None] = 'b7e3f2a9c4d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'toplist',
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('title', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('lead', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('intro', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('outro', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('title_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('lead_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('intro_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('outro_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('public', sa.Boolean(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('year'),
    )
    op.create_table(
        'topentry',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('place', sa.Integer(), nullable=False),
        sa.Column('player_id', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column('player_name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('verdict', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('stats', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('body', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('up_title', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('up_text', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('down_title', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('down_text', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('note_title', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('note', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('verdict_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('body_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('up_title_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('up_text_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('down_title_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('down_text_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('note_title_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('note_en', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('publish_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('year', 'place'),
    )
    op.create_index(op.f('ix_topentry_year'), 'topentry', ['year'], unique=False)
    op.create_index(op.f('ix_topentry_publish_at'), 'topentry', ['publish_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_topentry_publish_at'), table_name='topentry')
    op.drop_index(op.f('ix_topentry_year'), table_name='topentry')
    op.drop_table('topentry')
    op.drop_table('toplist')
