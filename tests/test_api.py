import pytest
from fastapi.testclient import TestClient

from askdata.api import create_app
from askdata.models import StubModel

GOOD = "```sql\nSELECT COUNT(*) FROM Customer\n```"


@pytest.fixture
def client(make_agent):
    def _c(responses):
        return TestClient(create_app(make_agent(StubModel(responses))))
    return _c


def test_health(client):
    r = client("x").get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["tables"] == 11


def test_ask_ok(client):
    r = client([GOOD]).post("/ask", json={"question": "How many customers?"})
    j = r.json()
    assert r.status_code == 200 and j["status"] == "ok" and j["rows"] == [[59]] and j["sql"] and j["attempts"] == 1


def test_ask_retries(client):
    j = client(["```sql\nSELECT x FROM y\n```", GOOD]).post("/ask", json={"question": "q"}).json()
    assert j["status"] == "ok" and j["attempts"] == 2


def test_ask_oneshot_mode(client):
    j = client(["```sql\nSELECT x FROM y\n```", GOOD]).post("/ask", json={"question": "q", "mode": "oneshot"}).json()
    assert j["status"] == "failed" and j["attempts"] == 1


def test_ask_refusal(client):
    j = client(["REFUSE: no such data"]).post("/ask", json={"question": "q"}).json()
    assert j["status"] == "refused" and j["refusal_reason"] == "no such data" and j["rows"] == []


def test_ask_write_is_blocked(client):
    j = client(["```sql\nDELETE FROM Customer\n```"]).post("/ask", json={"question": "q"}).json()
    assert j["status"] == "failed" and "guard" in j["error"].lower()


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "x", "mode": "bogus"}, {"question": "x" * 3000}])
def test_ask_validation(client, body):
    assert client("x").post("/ask", json=body).status_code == 422
