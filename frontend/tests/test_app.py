import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
import requests  # noqa: E402

import app as frontend  # noqa: E402

BOOKS = [{"id": 1, "title": "Clean Code", "author": "Robert C. Martin", "copies": 5}]


def fake_response(status, payload=None):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload if payload is not None else {}
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(str(status))
    return resp


@pytest.fixture
def client():
    with frontend.app.test_client() as c:
        yield c


def test_health(client):
    assert client.get("/health").get_json()["status"] == "ok"


@patch("app.requests.get")
def test_books_page(mock_get, client):
    mock_get.return_value = fake_response(200, BOOKS)
    r = client.get("/")
    assert r.status_code == 200
    assert b"Clean Code" in r.data
    assert b"LibraryApp v" in r.data


@patch("app.requests.get")
def test_borrows_page(mock_get, client):
    mock_get.return_value = fake_response(200, [{"id": 1, "book_title": "Clean Code", "member": "Amtul",
                                                 "quantity": 1, "created_at": "2026-12-20 10:00:00"}])
    r = client.get("/borrows")
    assert r.status_code == 200
    assert b"Amtul" in r.data


@patch("app.requests.post")
def test_borrow_success_redirects(mock_post, client):
    mock_post.return_value = fake_response(201, {"id": 1})
    r = client.post("/borrow", data={"book_id": "1", "member": "Amtul", "quantity": "1"})
    assert r.status_code == 302
    assert "/borrows" in r.headers["Location"]


@patch("app.requests.get")
@patch("app.requests.post")
def test_borrow_failure_shows_error(mock_post, mock_get, client):
    mock_post.return_value = fake_response(409, {"error": "not enough copies available"})
    mock_get.return_value = fake_response(200, BOOKS)
    r = client.post("/borrow", data={"book_id": "1", "member": "Amtul", "quantity": "3"})
    assert r.status_code == 409
    assert b"not enough copies available" in r.data


@patch("app.requests.get")
def test_stress(mock_get, client):
    mock_get.return_value = fake_response(200, {"iterations": 100000, "seconds": 0.1})
    assert client.get("/stress").status_code == 200


@patch("app.requests.get", side_effect=requests.ConnectionError("down"))
def test_backend_down(mock_get, client):
    r = client.get("/")
    assert r.status_code == 503
    assert b"not available" in r.data


def test_memory_load(monkeypatch):
    monkeypatch.setattr(frontend, "MEMORY_LOAD_MB", 1)
    monkeypatch.setattr(frontend, "MEMORY_HOLD_SECONDS", 0)
    r = frontend.app.test_client().get("/memory-load")
    assert r.status_code == 200 and r.get_json()["holding_mb"] == 1
