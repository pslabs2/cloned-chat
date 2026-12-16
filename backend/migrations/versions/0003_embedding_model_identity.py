"""Add model version and dimensions to stored embeddings."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE message_embeddings
        ADD COLUMN IF NOT EXISTS dimensions integer NOT NULL DEFAULT 768,
        ADD COLUMN IF NOT EXISTS model_version text NOT NULL DEFAULT ''
        """
    )
    op.execute(
        """
        ALTER TABLE message_embeddings
        ADD CONSTRAINT ck_message_embeddings_dimensions_positive
        CHECK (dimensions > 0)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_message_embeddings_model_dimensions
        ON message_embeddings (model, model_version, dimensions)
        """
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_message_embeddings_model_dimensions")
    op.execute(
        """
        ALTER TABLE message_embeddings
        DROP CONSTRAINT IF EXISTS ck_message_embeddings_dimensions_positive
        """
    )
    op.execute("ALTER TABLE message_embeddings DROP COLUMN IF EXISTS model_version")
    op.execute("ALTER TABLE message_embeddings DROP COLUMN IF EXISTS dimensions")
