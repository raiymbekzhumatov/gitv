"""Home page news in English beside the Russian

Revision ID: e4a7c1d9b3f6
Revises: d8b5f2c6a1e9
Create Date: 2026-12-20 00:02:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = 'e4a7c1d9b3f6'
down_revision: Union[str, Sequence[str], None] = 'd8b5f2c6a1e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('newsitem', sa.Column('text_en', sqlmodel.sql.sqltypes.AutoString(), server_default='', nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('newsitem', 'text_en')
