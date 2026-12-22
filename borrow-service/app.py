"""borrow-service: records who borrowed which book.

Before saving a borrow it asks catalog-service whether the book exists and
reserves the copies, so it depends on catalog-service and on the database.

Endpoints
  GET  /health
  GET  /metrics
  GET  /api/borrows             list borrows (newest first)
  POST /api/borrows             {"book_id", "member", "quantity"}
"""
import os
import time
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_flask_exporter import PrometheusMetrics

APP_VERSION = os.getenv("APP_VERSION", "1.0")
CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-service:5001")
TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///borrow.db")
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
db = SQLAlchemy(app)
metrics = PrometheusMetrics(app)
metrics.info("app_info", "Application info", service="borrow-service", version=APP_VERSION)


class Borrow(db.Model):
    __tablename__ = "borrows"
    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, nullable=False)
    book_title = db.Column(db.String(200), nullable=False)
    member = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "book_id": self.book_id,
            "book_title": self.book_title,
            "member": self.member,
            "quantity": self.quantity,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else None,
        }


def init_db(retries=30, delay=2):
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
            return
        except Exception as exc:
            print(f"[borrow-service] database not ready (attempt {attempt}): {exc}", flush=True)
            time.sleep(delay)
    raise RuntimeError("could not connect to the database")


@app.get("/health")
def health():
    return jsonify(status="ok", service="borrow-service", version=APP_VERSION)


@app.get("/api/borrows")
def list_borrows():
    borrows = Borrow.query.order_by(Borrow.id.desc()).all()
    return jsonify([b.to_dict() for b in borrows])


@app.post("/api/borrows")
def create_borrow():
    data = request.get_json(silent=True) or {}
    book_id = data.get("book_id")
    member = str(data.get("member", "")).strip()
    quantity = data.get("quantity")
    if not isinstance(book_id, int) or not member or not isinstance(quantity, int) or not 1 <= quantity <= 3:
        return jsonify(error="book_id, member and quantity (1-3) are required"), 400

    try:
        r = requests.get(f"{CATALOG_URL}/api/books/{book_id}", timeout=TIMEOUT)
        if r.status_code == 404:
            return jsonify(error="unknown book"), 404
        r.raise_for_status()
        book = r.json()

        r = requests.post(f"{CATALOG_URL}/api/books/{book_id}/reserve",
                          json={"quantity": quantity}, timeout=TIMEOUT)
        if r.status_code == 409:
            return jsonify(error="not enough copies available"), 409
        r.raise_for_status()
    except requests.RequestException as exc:
        return jsonify(error=f"catalog-service unavailable: {exc.__class__.__name__}"), 503

    borrow = Borrow(book_id=book_id, book_title=book["title"], member=member, quantity=quantity)
    db.session.add(borrow)
    db.session.commit()
    return jsonify(borrow.to_dict()), 201


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5002)))
