# Dubai AI Startup Scout — container image.
#
# NOTE: MLX runs on the *host* Mac Mini, not in here. This container reaches the
# host MLX server via MLX_BASE_URL=http://host.docker.internal:8080/v1
# (see docker-compose.yml / README).
FROM python:3.12-slim

# Faster, quieter, reproducible-ish Python in containers.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./

# Persist the SQLite DB + log outside the container's writable layer.
RUN mkdir -p /app/data && useradd --create-home --uid 10001 scout \
    && chown -R scout:scout /app
USER scout

VOLUME ["/app/data"]

# Default: the continuous 96h loop. Override with `--dry-run` for a one-shot pass.
ENTRYPOINT ["python", "main.py"]
