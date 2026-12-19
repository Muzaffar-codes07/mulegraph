import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from api.app import models  # noqa: F401 - register all ORM tables
from api.app.db import Base

fileConfig(context.config.config_file_name)

target_metadata = Base.metadata

engine = create_engine(os.environ["DATABASE_URL"])
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()
