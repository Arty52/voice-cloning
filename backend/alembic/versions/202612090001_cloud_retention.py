"""Persist user-selected cloud voice retention."""
from alembic import op
import sqlalchemy as sa

revision = "202612090001"
down_revision = "202611300001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("voices", sa.Column("cloud_retention", sa.String(16), nullable=False, server_default="normal"))


def downgrade() -> None:
    op.drop_column("voices", "cloud_retention")
