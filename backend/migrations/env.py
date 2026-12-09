import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import get_settings
from app.database import connect_with_retry, get_database_url
from app.models import Base

config = context.config
target_metadata = Base.metadata


def migrate(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run():
    engine = create_async_engine(get_database_url(), poolclass=pool.NullPool)
    try:
        connection = await connect_with_retry(engine, get_settings().database_connect_timeout)
        try:
            await connection.exec_driver_sql("SELECT pg_advisory_lock(1380140609)")
            try:
                await connection.run_sync(migrate)
                await connection.commit()
            finally:
                await connection.exec_driver_sql("SELECT pg_advisory_unlock(1380140609)")
        finally:
            await connection.close()
    finally:
        await engine.dispose()


asyncio.run(run())
