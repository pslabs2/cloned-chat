from pathlib import Path


def test_embedding_identity_migration_preserves_and_isolates_rows():
    migration = (
        Path(__file__).parents[1] / "migrations" / "versions" / "0003_embedding_model_identity.py"
    ).read_text()
    assert "ADD COLUMN IF NOT EXISTS dimensions integer" in migration
    assert "ADD COLUMN IF NOT EXISTS model_version text" in migration
    assert "SET model_version = ''" in migration
    assert "PRIMARY KEY (message_id, model, model_version, dimensions)" in migration
    assert "ix_message_embeddings_model_dimensions" in migration
