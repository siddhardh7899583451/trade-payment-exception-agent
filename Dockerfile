FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend/src \
    EXC_PROJECT_ROOT=/app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/src ./backend/src
COPY frontend ./frontend
COPY data/xsd ./data/xsd

RUN python -m exc_assistant.fixtures.cli --seed 42 --out /app/data/generated \
    && useradd --create-home --shell /bin/sh appuser \
    && chown -R appuser:appuser /app/data

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3)"

CMD ["uvicorn", "exc_assistant.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
