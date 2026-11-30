import pytest

from askdata import db
from askdata.agent import Agent
from askdata.config import ROOT, Settings
from askdata.guard import Guard
from askdata.models import StubModel
from askdata.traces import TraceStore

PII = frozenset({"email", "phone", "fax", "address", "postalcode"})


@pytest.fixture
def settings():
    return Settings(db_path=str(ROOT / "data" / "chinook.sqlite"))


@pytest.fixture
def conn(settings):
    return db.connect_readonly(settings.db_path)


@pytest.fixture
def guard():
    return Guard(max_rows=200, pii_columns=PII)


@pytest.fixture
def make_agent(conn, guard):
    def _make(model, **kw):
        return Agent(conn, model, guard, traces=kw.pop("traces", TraceStore(":memory:")), pii=PII, **kw)
    return _make
