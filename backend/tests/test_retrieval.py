import asyncio
import uuid

from app.config import Settings
from app.conversations import HistoryMessage
from app.retrieval import retrieve_older


def test_none_embedding_model_disables_retrieval_before_database_access():
    class UnexpectedSession:
        async def execute(self, *_args, **_kwargs):
            raise AssertionError("database access should not occur")

    older = [HistoryMessage(uuid.uuid4(), "user", "older message")]
    settings = Settings(history_retrieved_messages=5)

    assert (
        asyncio.run(
            retrieve_older(
                UnexpectedSession(),
                uuid.uuid4(),
                older,
                "query",
                None,
                settings,
            )
        )
        == []
    )
