"""Versioned voice recipes and retained source references."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "202611300001"
down_revision = "202607010003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("voices", sa.Column("voice_definition", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_table(
        "voice_recipe_sources",
        sa.Column("voice_id", sa.String(128), sa.ForeignKey("voices.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source_voice_id", sa.String(128), sa.ForeignKey("voices.id", ondelete="RESTRICT"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("voice_recipe_sources")
    op.drop_column("voices", "voice_definition")
