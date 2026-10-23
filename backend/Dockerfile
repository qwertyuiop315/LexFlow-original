FROM python:3.12-slim

WORKDIR /app

COPY requirements-cloud.txt .
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgomp1 libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements-cloud.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
COPY models ./models

ENV PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["sh", "-c", "alembic -c alembic.ini upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
