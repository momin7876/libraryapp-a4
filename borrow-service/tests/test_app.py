import os
import sys
from unittest.mock import MagicMock, patch

import tempfile
from pathlib import Path
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(tempfile.gettempdir()) / "test_borrow.db").as_posix()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
import requests  # noqa: E402

import app as borrow  # noqa: E402


def fake_response(status, payload=None):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload or {}
    if status >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(str(status))
    else:
        resp.raise_for_status.return_value = None
    return resp


@pytest.fixture
def client():
    with borrow.app.app_context():
        borrow.db.drop_all()
        borrow.db.create_all()
    with borrow.app.test_client() as c:
        yield c


BOOK = {"id": 1, "title": "Clean Code", "author": "Robert C. Martin", "copies": 5}
VALID = {"book_id": 1, "member": "Amtul", "quantity": 1}


def test_health(client):
    assert client.get("/health").get_json()["status"] == "ok"


def test_list_borrows_empty(client):
    r = client.get("/api/borrows")
    assert r.status_code == 200
    assert r.get_json() == []


@patch("app.requests.post")
@patch("app.requests.get")
def test_create_borrow(mock_get, mock_post, client):
    mock_get.return_value = fake_response(200, BOOK)
    mock_post.return_value = fake_response(200, {**BOOK, "copies": 4})
    r = client.post("/api/borrows", json=VALID)
    assert r.status_code == 201
    assert r.get_json()["book_title"] == "Clean Code"
    assert len(client.get("/api/borrows").get_json()) == 1


@patch("app.requests.get")
def test_unknown_book(mock_get, client):
    mock_get.return_value = fake_response(404)
    assert client.post("/api/borrows", json=VALID).status_code == 404


@patch("app.requests.post")
@patch("app.requests.get")
def test_not_enough_copies(mock_get, mock_post, client):
    mock_get.return_value = fake_response(200, BOOK)
    mock_post.return_value = fake_response(409)
    r = client.post("/api/borrows", json=VALID)
    assert r.status_code == 409
    assert client.get("/api/borrows").get_json() == []


def test_validation(client):
    r = client.post("/api/borrows", json={"book_id": 1, "member": "", "quantity": 9})
    assert r.status_code == 400


@patch("app.requests.get", side_effect=requests.ConnectionError("down"))
def test_catalog_down(mock_get, client):
    assert client.post("/api/borrows", json=VALID).status_code == 503
