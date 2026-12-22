import os
import sys

import tempfile
from pathlib import Path
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(tempfile.gettempdir()) / "test_catalog.db").as_posix()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import app as catalog  # noqa: E402


@pytest.fixture
def client():
    with catalog.app.app_context():
        catalog.db.drop_all()
        catalog.db.create_all()
        catalog.db.session.add_all([
            catalog.Book(title="Book A", author="Author A", copies=3),
            catalog.Book(title="Book B", author="Author B", copies=0),
        ])
        catalog.db.session.commit()
    with catalog.app.test_client() as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"


def test_list_books(client):
    r = client.get("/api/books")
    assert r.status_code == 200
    assert [b["title"] for b in r.get_json()] == ["Book A", "Book B"]


def test_get_book(client):
    r = client.get("/api/books/1")
    assert r.status_code == 200
    assert r.get_json()["copies"] == 3


def test_get_missing_book(client):
    assert client.get("/api/books/999").status_code == 404


def test_create_book(client):
    r = client.post("/api/books", json={"title": "New", "author": "Me", "copies": 2})
    assert r.status_code == 201
    assert r.get_json()["id"] == 3


def test_create_book_validation(client):
    r = client.post("/api/books", json={"title": "", "author": "Me", "copies": -1})
    assert r.status_code == 400


def test_reserve_reduces_copies(client):
    r = client.post("/api/books/1/reserve", json={"quantity": 2})
    assert r.status_code == 200
    assert r.get_json()["copies"] == 1


def test_reserve_too_many(client):
    r = client.post("/api/books/2/reserve", json={"quantity": 1})
    assert r.status_code == 409


def test_reserve_invalid_quantity(client):
    assert client.post("/api/books/1/reserve", json={"quantity": 0}).status_code == 400


def test_cpu_endpoint(client):
    r = client.get("/api/cpu?n=1000")
    assert r.status_code == 200
    assert r.get_json()["iterations"] == 1000


def test_metrics_endpoint(client):
    client.get("/health")
    r = client.get("/metrics")
    assert r.status_code == 200
    assert b"flask_http_request_total" in r.data
