"""Alembic environment: the database is DATABASE_URL, the schema api.models."""

from logging.config import fileConfig

from alembic import context

from api import models  # noqa: F401  registers the tables on Base.metadata
from api.db import Base, engine

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)

with engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata,
                      render_as_batch=connection.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()
