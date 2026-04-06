FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md /app/
COPY src /app/src

RUN pip install --no-cache-dir .

ENV FZU_WATCH_FOLDERS=/data \
    FZU_RECURSIVE=1 \
    FZU_DELETE_SOURCE=0 \
    FZU_STABLE_SECONDS=45 \
    FZU_SCAN_INTERVAL=10 \
    FZU_ERROR_RETRY_SECONDS=300

ENTRYPOINT ["python", "-m", "fast_zip_unpack.entrypoint"]
