"""frontend: the web pages users see. It calls catalog-service and borrow-service over REST.

Pages / endpoints
  GET  /            list of books + borrow form
  POST /borrow      submit the borrow form
  GET  /borrows     list of borrows
  GET  /stress      calls catalog-service /api/cpu (used by the load test)
  GET  /memory-load  holds extra memory for a minute (used to test the autoscaler)
  GET  /health
  GET  /metrics
"""
import os
import socket
import threading
import time

import requests
from flask import Flask, jsonify, redirect, render_template, request, url_for
from prometheus_flask_exporter import PrometheusMetrics

APP_VERSION = os.getenv("APP_VERSION", "3.0")
CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-service:5001")
BORROW_URL = os.getenv("BORROW_URL", "http://borrow-service:5002")
TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))
MEMORY_LOAD_MB = int(os.getenv("MEMORY_LOAD_MB", "200"))
MEMORY_HOLD_SECONDS = int(os.getenv("MEMORY_HOLD_SECONDS", "60"))

app = Flask(__name__)
metrics = PrometheusMetrics(app)
metrics.info("app_info", "Application info", service="frontend", version=APP_VERSION)


@app.context_processor
def inject_version():
    return {"version": APP_VERSION}


def fetch_books():
    r = requests.get(f"{CATALOG_URL}/api/books", timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


@app.get("/")
def index():
    try:
        books = fetch_books()
    except requests.RequestException:
        return render_template("index.html", books=[], error="The catalog is not available right now."), 503
    return render_template("index.html", books=books, error=None)


@app.post("/borrow")
def borrow():
    try:
        payload = {
            "book_id": int(request.form.get("book_id", "0")),
            "member": request.form.get("member", "").strip(),
            "quantity": int(request.form.get("quantity", "1")),
        }
    except ValueError:
        payload = None

    error, status = None, 400
    if payload is None:
        error = "Please fill in the form correctly."
    else:
        try:
            r = requests.post(f"{BORROW_URL}/api/borrows", json=payload, timeout=TIMEOUT)
            if r.status_code == 201:
                return redirect(url_for("borrows", ok=1))
            error, status = r.json().get("error", "Could not borrow the book."), r.status_code
        except requests.RequestException:
            error, status = "The borrow service is not available right now.", 503

    try:
        books = fetch_books()
    except requests.RequestException:
        books = []
    return render_template("index.html", books=books, error=error), status


@app.get("/borrows")
def borrows():
    try:
        r = requests.get(f"{BORROW_URL}/api/borrows", timeout=TIMEOUT)
        r.raise_for_status()
        items, error, status = r.json(), None, 200
    except requests.RequestException:
        items, error, status = [], "The borrow service is not available right now.", 503
    return render_template("borrows.html", borrows=items, error=error,
                           ok=request.args.get("ok") == "1"), status


@app.get("/stress")
def stress():
    try:
        r = requests.get(f"{CATALOG_URL}/api/cpu", timeout=30)
        r.raise_for_status()
        return jsonify(r.json())
    except requests.RequestException:
        return jsonify(error="catalog-service unavailable"), 503


_memory_lock = threading.Lock()
_memory = {"block": None, "release_at": 0.0}


def _release_memory_when_idle():
    while True:
        with _memory_lock:
            remaining = _memory["release_at"] - time.monotonic()
            if remaining <= 0:
                _memory["block"] = None
                return
        time.sleep(remaining)


@app.get("/memory-load")
def memory_load():
    """Hold one fixed block of memory in this pod until no request has come for a minute."""
    with _memory_lock:
        _memory["release_at"] = time.monotonic() + MEMORY_HOLD_SECONDS
        if _memory["block"] is None:
            _memory["block"] = bytearray(b"x") * (MEMORY_LOAD_MB * 1024 * 1024)
            threading.Thread(target=_release_memory_when_idle, daemon=True).start()
    return jsonify(pod=socket.gethostname(), holding_mb=MEMORY_LOAD_MB)


@app.get("/health")
def health():
    return jsonify(status="ok", service="frontend", version=APP_VERSION)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))
