"""Games cancelled by hand on the match page: never played, so left off it as well as out of the statistics

Revision ID: a4d2c8e6f1b3
Revises: f3c8a1d6b924
Create Date: 2026-12-15 00:01:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a4d2c8e6f1b3'
down_revision: Union[str, Sequence[str], None] = 'f3c8a1d6b924'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('annulledgame') as batch_op:
        batch_op.add_column(sa.Column('cancelled', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('annulledgame') as batch_op:
        batch_op.drop_column('cancelled')
