import os

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

load_dotenv()

import app.models  # noqa: E402,F401
from app.core.config import get_settings  # noqa: E402
from app.core.storage import storage  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.exit("Set TEST_DATABASE_URL to a separate test database.")
    if url == get_settings().database_url:
        pytest.exit("TEST_DATABASE_URL must differ from DATABASE_URL.")
    eng = create_engine(url, pool_pre_ping=True, connect_args={
        "connect_timeout": 15,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 5,
    },)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)


@pytest.fixture
def Session(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def client(engine, Session, tmp_path, monkeypatch):
    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    monkeypatch.setattr(storage, "root", tmp_path)
    with engine.begin() as c:
        c.execute(text("TRUNCATE passport_entries, transformations, "
                       "dataset_versions, datasets RESTART IDENTITY CASCADE"))
    c = TestClient(app)
    c.headers.update({"X-API-Key": get_settings().api_key})
    yield c
    app.dependency_overrides.clear()