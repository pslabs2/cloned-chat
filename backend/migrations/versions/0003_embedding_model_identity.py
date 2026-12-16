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
        ADD COLUMN IF NOT EXISTS dimensions integer,
        ADD COLUMN IF NOT EXISTS model_version text
        """
    )
    op.execute(
        """
        UPDATE message_embeddings
        SET dimensions = 768
        WHERE dimensions IS NULL
        """
    )
    op.execute(
        """
        UPDATE message_embeddings
        SET model_version = ''
        WHERE model_version IS NULL
        """
    )
    op.execute(
        """
        ALTER TABLE message_embeddings
        ALTER COLUMN dimensions SET NOT NULL,
        ALTER COLUMN model_version SET NOT NULL
        """
    )
    op.execute(
        """
        ALTER TABLE message_embeddings
        DROP CONSTRAINT IF EXISTS message_embeddings_pkey
        """
    )
    op.execute(
        """
        ALTER TABLE message_embeddings
        ADD CONSTRAINT message_embeddings_pkey
        PRIMARY KEY (message_id, model, model_version, dimensions)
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
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_message_embeddings_embedding_cosine
        ON message_embeddings USING hnsw (embedding vector_cosine_ops)
        """
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_message_embeddings_embedding_cosine")
    op.execute("DROP INDEX IF EXISTS ix_message_embeddings_model_dimensions")
    op.execute(
        """
        ALTER TABLE message_embeddings
        DROP CONSTRAINT IF EXISTS ck_message_embeddings_dimensions_positive
        """
    )
    op.execute(
        """
        ALTER TABLE message_embeddings
        DROP CONSTRAINT IF EXISTS message_embeddings_pkey
        """
    )
    op.execute(
        """
        DELETE FROM message_embeddings a
        USING message_embeddings b
        WHERE a.ctid < b.ctid
          AND a.message_id = b.message_id
          AND a.model = b.model
        """
    )
    op.execute(
        """
        ALTER TABLE message_embeddings
        ADD CONSTRAINT message_embeddings_pkey PRIMARY KEY (message_id, model)
        """
    )
    op.execute("ALTER TABLE message_embeddings DROP COLUMN IF EXISTS model_version")
    op.execute("ALTER TABLE message_embeddings DROP COLUMN IF EXISTS dimensions")
