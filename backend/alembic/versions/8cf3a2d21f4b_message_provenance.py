"""Track complete source provenance for saved Knowledge messages."""

import sqlalchemy as sa

from alembic import op

revision = "8cf3a2d21f4b"
down_revision = "d523b91ea8b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("source_document_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "source_document_ids")
