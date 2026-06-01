#!/bin/bash
set -euo pipefail

MODEL="${SURYA_MODEL_CHECKPOINT:-datalab-to/surya-ocr-2}"
VLLM_HOST="${VLLM_HOST:-127.0.0.1}"
VLLM_PORT="${VLLM_PORT:-8000}"
OCR_VLLM_DTYPE="${OCR_VLLM_DTYPE:-float16}"
OCR_VLLM_MAX_MODEL_LEN="${OCR_VLLM_MAX_MODEL_LEN:-8192}"
OCR_VLLM_MAX_NUM_SEQS="${OCR_VLLM_MAX_NUM_SEQS:-4}"
OCR_VLLM_MAX_NUM_BATCHED_TOKENS="${OCR_VLLM_MAX_NUM_BATCHED_TOKENS:-2048}"
OCR_VLLM_GPU_MEMORY_UTILIZATION="${OCR_VLLM_GPU_MEMORY_UTILIZATION:-0.80}"
VLLM_HEALTH_TIMEOUT="${VLLM_HEALTH_TIMEOUT:-600}"

cleanup() {
    if [[ -n "${VLLM_PID:-}" ]] && kill -0 "${VLLM_PID}" 2>/dev/null; then
        kill "${VLLM_PID}" 2>/dev/null || true
        wait "${VLLM_PID}" 2>/dev/null || true
    fi
}

trap cleanup EXIT INT TERM

echo "Starting vLLM for ${MODEL}..."
vllm serve "${MODEL}" \
    --host "${VLLM_HOST}" \
    --port "${VLLM_PORT}" \
    --dtype "${OCR_VLLM_DTYPE}" \
    --max-model-len "${OCR_VLLM_MAX_MODEL_LEN}" \
    --max-num-seqs "${OCR_VLLM_MAX_NUM_SEQS}" \
    --max-num-batched-tokens "${OCR_VLLM_MAX_NUM_BATCHED_TOKENS}" \
    --gpu-memory-utilization "${OCR_VLLM_GPU_MEMORY_UTILIZATION}" \
    --enable-prefix-caching \
    --trust-remote-code \
    --served-model-name "${MODEL}" \
    --mm-processor-kwargs '{"min_pixels": 3136, "max_pixels": 6291456}' &

VLLM_PID=$!

echo "Waiting for vLLM health at http://${VLLM_HOST}:${VLLM_PORT}/health ..."
for ((i = 0; i < VLLM_HEALTH_TIMEOUT; i++)); do
    if curl -sf "http://${VLLM_HOST}:${VLLM_PORT}/health" >/dev/null; then
        echo "vLLM is ready."
        break
    fi
    if ! kill -0 "${VLLM_PID}" 2>/dev/null; then
        echo "vLLM process exited before becoming healthy." >&2
        exit 1
    fi
    sleep 1
done

if ! curl -sf "http://${VLLM_HOST}:${VLLM_PORT}/health" >/dev/null; then
    echo "Timed out waiting for vLLM after ${VLLM_HEALTH_TIMEOUT}s." >&2
    exit 1
fi

export SURYA_INFERENCE_URL="${SURYA_INFERENCE_URL:-http://${VLLM_HOST}:${VLLM_PORT}/v1}"
export SURYA_INFERENCE_BACKEND="${SURYA_INFERENCE_BACKEND:-vllm}"

echo "Starting OCR API on :8090 (Surya inference URL: ${SURYA_INFERENCE_URL})"
exec /app/.uv_env/bin/uvicorn app.main:app --host 0.0.0.0 --port 8090 --app-dir /app