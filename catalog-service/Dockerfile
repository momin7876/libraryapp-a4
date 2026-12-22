FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=5001
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser
EXPOSE 5001
# 1 worker + 4 threads: all Prometheus metrics stay in one process
CMD gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --access-logfile - app:app
