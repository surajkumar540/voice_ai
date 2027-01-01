import os

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, make_url, select, text
from sqlalchemy.orm import Session


def _test_database_url() -> str:
    """The database from .env, with "_test" appended to its name."""
    if url := os.environ.get("TEST_DATABASE_URL"):
        return url
    env_file = os.path.join(os.path.dirname(__file__), "..", "..", ".env")
    url = make_url(dotenv_values(env_file)["DATABASE_URL"])
    return url.set(database=f"{url.database}_test").render_as_string(hide_password=False)


TEST_URL = _test_database_url()

# The app itself gets a dummy URL, so tests can never touch the real database.
# Port 1 has nothing listening, so a real connection attempt fails.
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@127.0.0.1:1/test"


@pytest.fixture(scope="session")
def engine():
    """Create the test database if needed and build it with the migrations."""
    from alembic import command
    from alembic.config import Config

    url = make_url(TEST_URL)
    # The schema is dropped below, so refuse anything that is not a test database.
    assert url.database.endswith("_test"), "Test database name must end with _test"

    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": url.database},
        )
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()

    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))

    config = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    config.attributes["url"] = url
    command.upgrade(config, "head")

    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    """A session on an empty database that holds only the demo clinic."""
    from app.db.models import Base
    from app.seed import seed

    tables = ", ".join(Base.metadata.tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    with Session(engine) as session:
        seed(session)
        yield session


@pytest.fixture
def doctors(db):
    """Ids of the seeded doctors, in order."""
    from app.db.models import Doctor

    return list(db.scalars(select(Doctor.id).order_by(Doctor.id)))
