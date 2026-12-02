FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && mkdir -p /data \
    && chown 10001:10001 /data
COPY app.py schema.sql ./
COPY templates/ templates/

ENV PORTAL_HOST=0.0.0.0 \
    PORTAL_DB=/data/portal.sqlite3 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["python", "app.py"]
