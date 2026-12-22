"""catalog-service: keeps the list of books and how many copies are available.

Endpoints
  GET  /health                      liveness / readiness check
  GET  /metrics                     Prometheus metrics (added by prometheus-flask-exporter)
  GET  /api/books                   list all books
  GET  /api/books/<id>              one book
  POST /api/books                   add a book  {"title", "author", "copies"}
  POST /api/books/<id>/reserve      take copies {"quantity"}  (called by borrow-service)
  GET  /api/cpu                     CPU-heavy work, used to trigger autoscaling
"""
import hashlib
import os
import time

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_flask_exporter import PrometheusMetrics

APP_VERSION = os.getenv("APP_VERSION", "1.0")

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///catalog.db")
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
db = SQLAlchemy(app)
metrics = PrometheusMetrics(app)
metrics.info("app_info", "Application info", service="catalog-service", version=APP_VERSION)


class Book(db.Model):
    __tablename__ = "books"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(120), nullable=False)
    copies = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {"id": self.id, "title": self.title, "author": self.author, "copies": self.copies}


SEED_BOOKS = [
    ("Clean Code", "Robert C. Martin", 5),
    ("The Phoenix Project", "Gene Kim", 4),
    ("Kubernetes Up & Running", "Brendan Burns", 3),
    ("Site Reliability Engineering", "Betsy Beyer", 6),
    ("The Art of Computer Security", "Ross Anderson", 2),
]


def init_db(retries=30, delay=2):
    """Create tables and seed books. Retries because the database may start after us."""
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
                if Book.query.count() == 0:
                    db.session.add_all(Book(title=t, author=a, copies=c) for t, a, c in SEED_BOOKS)
                    db.session.commit()
            return
        except Exception as exc:  # database not ready yet
            print(f"[catalog-service] database not ready (attempt {attempt}): {exc}", flush=True)
            time.sleep(delay)
    raise RuntimeError("could not connect to the database")


@app.get("/health")
def health():
    return jsonify(status="ok", service="catalog-service", version=APP_VERSION)


@app.get("/api/books")
def list_books():
    books = Book.query.order_by(Book.id).all()
    return jsonify([b.to_dict() for b in books])


@app.get("/api/books/<int:book_id>")
def get_book(book_id):
    book = db.session.get(Book, book_id)
    if book is None:
        return jsonify(error="book not found"), 404
    return jsonify(book.to_dict())


@app.post("/api/books")
def create_book():
    data = request.get_json(silent=True) or {}
    title = str(data.get("title", "")).strip()
    author = str(data.get("author", "")).strip()
    copies = data.get("copies", 0)
    if not title or not author or not isinstance(copies, int) or copies < 0:
        return jsonify(error="title, author and a non-negative integer copies are required"), 400
    book = Book(title=title, author=author, copies=copies)
    db.session.add(book)
    db.session.commit()
    return jsonify(book.to_dict()), 201


@app.post("/api/books/<int:book_id>/reserve")
def reserve(book_id):
    data = request.get_json(silent=True) or {}
    quantity = data.get("quantity")
    if not isinstance(quantity, int) or quantity < 1:
        return jsonify(error="quantity must be a positive integer"), 400
    # with_for_update locks the row in PostgreSQL so two requests cannot take the same copy
    book = db.session.get(Book, book_id, with_for_update=True)
    if book is None:
        db.session.rollback()
        return jsonify(error="book not found"), 404
    if book.copies < quantity:
        db.session.rollback()
        return jsonify(error="not enough copies available", available=book.copies), 409
    book.copies -= quantity
    db.session.commit()
    return jsonify(book.to_dict())


@app.get("/api/cpu")
def cpu():
    """Burns CPU on purpose so the Horizontal Pod Autoscaler has something to react to."""
    iterations = min(int(request.args.get("n", 200000)), 1000000)
    start = time.time()
    digest = b"libraryapp"
    for _ in range(iterations):
        digest = hashlib.sha256(digest).digest()
    return jsonify(iterations=iterations, seconds=round(time.time() - start, 4))


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5001)))
