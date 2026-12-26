"""add_import_batch_file_metadata

Revision ID: a1b2c3d4e5f6
Revises: 403c9194a314
Create Date: 2026-12-26 18:10:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = '403c9194a314'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'import_batches',
        sa.Column('file_format', sa.String(length=10), server_default=sa.text("'csv'"), nullable=False),
    )
    op.add_column(
        'import_batches',
        sa.Column('encoding', sa.String(length=20), nullable=True),
    )
    op.add_column(
        'import_batches',
        sa.Column('delimiter', sa.String(length=5), nullable=True),
    )
    op.create_check_constraint(
        op.f('ck_import_batches_valid_file_format'),
        'import_batches',
        "file_format = 'csv'",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f('ck_import_batches_valid_file_format'),
        'import_batches',
        type_='check',
    )
    op.drop_column('import_batches', 'delimiter')
    op.drop_column('import_batches', 'encoding')
    op.drop_column('import_batches', 'file_format')
