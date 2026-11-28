FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY studio ./studio
COPY config ./config
COPY assets ./assets
COPY scripts ./scripts
RUN pip install --no-cache-dir -e . && scripts/fetch_models.sh

ENV STUDIO_DATA_DIR=/app/data PYTHONUNBUFFERED=1
VOLUME ["/app/data"]
EXPOSE 8000
CMD ["studio", "dashboard", "--host", "0.0.0.0", "--port", "8000"]
