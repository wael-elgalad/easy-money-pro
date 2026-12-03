FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

# run migrations then serve (Render injects $PORT; 3010 keeps local/dev unchanged)
CMD alembic upgrade head && python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-3010}"
