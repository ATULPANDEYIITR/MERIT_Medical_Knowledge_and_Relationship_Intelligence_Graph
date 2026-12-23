FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MERIT_HOST=0.0.0.0 \
    MERIT_PORT=8000 \
    MERIT_DB_PATH=/app/data/merit.db

WORKDIR /app
COPY main.py ./main.py
COPY src ./src
COPY scripts ./scripts
RUN addgroup --system merit && adduser --system --ingroup merit merit \
    && mkdir -p /app/data \
    && chown -R merit:merit /app

USER merit
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1

CMD ["python", "main.py"]
