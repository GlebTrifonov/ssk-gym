from logging.config import fileConfig

from alembic import context

from app.database import engine as app_engine
from app.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

# Tests pass their own engine; otherwise use the one from the app.
engine = context.config.attributes.get("engine", app_engine)

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)

    with context.begin_transaction():
        context.run_migrations()
