# syntax=docker/dockerfile:1

FROM python:3.14-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app --create-home app

COPY pyproject.toml README.md ./
COPY src ./src

RUN python -m venv /app/.venv \
    && python -m pip install --upgrade pip \
    && python -m pip install .

USER app

# The image is shared by both runtime workloads. Kubernetes overrides this
# command for the scheduled scraper.
CMD ["python", "-m", "src.worker.main"]
