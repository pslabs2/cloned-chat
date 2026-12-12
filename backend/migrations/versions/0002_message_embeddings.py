"""Store model-specific conversation message embeddings."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE message_embeddings (
            message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            model text NOT NULL,
            embedding vector(768) NOT NULL,
            PRIMARY KEY (message_id, model)
        )
        """
    )


def downgrade():
    op.execute("DROP TABLE message_embeddings")
