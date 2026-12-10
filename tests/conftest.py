import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app import database
from app.main import create_app
from app.services import scanner, telegram_bot


@pytest.fixture()
def test_db_session(tmp_path, monkeypatch):
    db_file = tmp_path / "test_radar.db"
    url = f"sqlite:///{db_file.as_posix()}"
    eng = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _):
        c = dbapi_conn.cursor()
        c.execute("PRAGMA foreign_keys=ON;")
        c.close()

    TestingSession = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    database.init_db(target_engine=eng)

    monkeypatch.setattr(database, "engine", eng)
    monkeypatch.setattr(database, "SessionLocal", TestingSession)
    monkeypatch.setattr(scanner, "SessionLocal", TestingSession)
    monkeypatch.setattr(telegram_bot, "SessionLocal", TestingSession)

    yield TestingSession
    eng.dispose()


@pytest.fixture()
def api_client(test_db_session):
    app = create_app(enable_lifespan=False)

    def _override_db():
        db = test_db_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[database.get_db] = _override_db
    with TestClient(app) as client:
        yield client
