FROM vllm/vllm-openai:v0.20.1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock ./
ENV UV_PROJECT_ENVIRONMENT=.uv_env
RUN uv sync --frozen --no-install-project

ENV HF_HOME=/root/.cache/huggingface
ENV HUGGINGFACE_HUB_CACHE=/root/.cache/huggingface
ENV SURYA_INFERENCE_URL=http://127.0.0.1:8000/v1
ENV SURYA_INFERENCE_BACKEND=vllm

COPY app ./app
COPY entrypoint.sh ./entrypoint.sh
RUN chmod +x ./entrypoint.sh

EXPOSE 8090

ENTRYPOINT ["./entrypoint.sh"]
