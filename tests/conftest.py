"""
pytest fixtures for URL Shortener.

Sets DATABASE_URL / SECRET_KEY before importing the app so auth and DB
initialize against the test database.
"""

import os

from dotenv import load_dotenv

load_dotenv()

test_url = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql://shortener:shortener@localhost:5432/shortener_test",
)
os.environ["DATABASE_URL"] = test_url
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
os.environ["CACHE_ENABLED"] = "false"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.main import app
from app.models import Base


@pytest.fixture(scope="session")
def engine():
    """Create an engine for the test database

    Returns:
        Engine: Engine for the test database
    """
    eng = create_engine(test_url)
    # Ensure the test database exists (dev convenience).
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        admin_url = test_url.rsplit("/", 1)[0] + "/postgres"
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        db_name = test_url.rsplit("/", 1)[-1]
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": db_name},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{db_name}"'))
        admin.dispose()
        eng = create_engine(test_url)

    yield eng
    eng.dispose()


@pytest.fixture(scope="session", autouse=True)
def _create_schema(engine):
    """Create a schema for the test database
    
    Args:
        engine: Engine for the test database

    """
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture(scope="function")
def connection(engine):
    """Create a connection for the test database
    
    Args:
        engine: Engine for the test database
    
    Returns:
        Connection: Connection for the test database
    """
    conn = engine.connect()
    transaction = conn.begin()
    yield conn
    transaction.rollback()
    conn.close()


@pytest.fixture(scope="function")
def db_session(connection):
    """Create a database session for the test database
    
    Args:
        connection: Connection for the test database
    
    Returns:
        Session: Database session for the test database
    """
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()


@pytest.fixture(scope="function")
def client(db_session):
    """Create a test client for the test database
    
    Args:
        db_session: Database session for the test database
    
    Returns:
        TestClient: Test client for the test database
    """
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
