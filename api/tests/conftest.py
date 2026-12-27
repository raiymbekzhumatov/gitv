import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.services import site_settings


@pytest.fixture(autouse=True)
def default_settings():
    """Admins' settings at their defaults, never read from gitv.db."""
    site_settings.use_defaults()
    yield
    site_settings.use_defaults()


@pytest.fixture(autouse=True)
def challonge_usage(tmp_path, monkeypatch):
    """Challonge's API use counted in a file of the test's own, with nothing fetched yet."""
    from app.services import challonge

    monkeypatch.setattr(challonge, "USAGE_FILE", tmp_path / "challonge-usage.json")
    monkeypatch.setattr(challonge, "_cache", {})
    monkeypatch.setattr(challonge, "_community_ids", {})
    return challonge.USAGE_FILE


@pytest.fixture(autouse=True)
def no_competitions(monkeypatch):
    """The site's newer tournaments: none, never asked for."""
    from app.services import competitions

    monkeypatch.setattr(competitions, "fetch_competitions", lambda client: [])


@pytest.fixture
def session():
    """An empty in-memory database: tests never touch gitv.db."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
