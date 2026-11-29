from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import settings
from app.db.base import Base
from app import models  # noqa: F401 - Register the mapped tables for migration comparisons.

target_metadata = Base.metadata


def migrate(connection):
    context.configure(
        connection=connection, target_metadata=target_metadata, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=settings().database_url, target_metadata=target_metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
elif connection := context.config.attributes.get("connection"):
    migrate(connection)
else:
    engine = create_engine(settings().database_url, poolclass=pool.NullPool)
    with engine.begin() as connection:
        migrate(connection)
