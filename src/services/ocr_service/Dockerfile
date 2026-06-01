FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
ENV UV_PROJECT_ENVIRONMENT=.uv_env
RUN uv sync --frozen --no-install-project

COPY app ./app

CMD ["/app/.uv_env/bin/python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8090"]