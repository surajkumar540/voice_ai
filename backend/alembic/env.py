"""Alembic environment: connects to the database and runs migrations."""

from alembic import context
from sqlalchemy import create_engine

from app.config import settings
from app.db.models import Base

# Tests pass their own URL through config.attributes.
url = context.config.attributes.get("url") or settings.database_url

engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
