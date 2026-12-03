import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import database, seed
from app.config import settings
from app.database import Base
from app.main import app


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    db_path = tmp_path / "test.sqlite3"
    test_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    database.engine = test_engine
    seed.engine = test_engine
    database.SessionLocal.configure(bind=test_engine, autoflush=False, expire_on_commit=False)
    settings.storage_dir = tmp_path / "storage"
    settings.monetary_tolerance = 5.0
    Base.metadata.drop_all(test_engine)
    Base.metadata.create_all(test_engine)
    yield
    test_engine.dispose()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
