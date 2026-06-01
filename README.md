# Telegram Clean Document Bot

Монорепозиторий для управления документами через Telegram-бота с OCR, маскированием PII и конвертацией форматов.

## Архитектура

Проект состоит из нескольких Docker-сервисов:

| Сервис | Назначение | Порт |
|--------|------------|------|
| `bot` | Telegram-бот (Clean Architecture) | — |
| `processing-api` | WebSocket API: OCR, mask, convert | 8080 |
| `ocr-service` | Surya OCR 2 + vLLM, модель с HuggingFace | 8090 |
| `postgres` | Метаданные документов | 5433 (host) → 5432 (container) |
| `redis` | Сессии пользователей (TTL 15 мин) | 6379 |
| `minio` | Хранение файлов | 9000, 9001 (console) |

```mermaid
flowchart LR
  bot[bot] -->|WebSocket| processing[processing-api]
  processing -->|HTTP /ocr| ocr[ocr-service]
  processing --> minio[MinIO]
  processing --> postgres[PostgreSQL]
  bot --> redis[Redis]
  bot --> postgres
  bot --> minio
```

### Telegram-бот

Бот отвечает за Telegram-сценарии:
- идентификация пользователя по `telegram_id`;
- создание/получение UUID пользователя в PostgreSQL;
- загрузка файлов в MinIO;
- Redis-сессия с TTL 15 минут;
- список документов с LRU-сортировкой;
- мультивыбор документов;
- запуск операций `mask`, `ocr`, `convert` через WebSocket API;
- история документов за месяц;
- скачивание исходника, расшифровки и маскированной версии;
- удаление документов.

OCR, маскирование и конвертация выполняются сервисами `processing-api` и `ocr-service`.

## Запуск

```bash
cp env.example .env
# заполнить BOT_TOKEN и при необходимости другие переменные
docker compose up --build
```

### Требования для OCR

`ocr-service` — один контейнер на базе `vllm/vllm-openai`:

1. при старте поднимает vLLM с моделью Surya OCR 2 (`datalab-to/surya-ocr-2`);
2. скачивает веса с HuggingFace (кэш: volume `hf-cache`);
3. отдаёт `POST /ocr` для `processing-api`.

Требования:

- NVIDIA GPU с минимум 8 GB VRAM (рекомендуется 16+ GB для больших документов)
- драйвер ≥550.54.14 (Linux / WSL2)
- [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
- доступ к HuggingFace при первом запуске

На GPU с 8 GB (например RTX 4060 Mobile) vLLM запускается с консервативными параметрами памяти. При OOM уменьшите `OCR_VLLM_GPU_MEMORY_UTILIZATION` или `OCR_VLLM_MAX_MODEL_LEN` в `docker-compose.yml`.

#### Ошибка `could not select device driver "nvidia"`

GPU виден в `nvidia-smi`, но Docker не настроен на NVIDIA runtime. Проверка:

```bash
docker info | grep -i nvidia    # должно быть: nvidia
nvidia-smi                      # GPU на хосте
```

**Docker Desktop (Windows + WSL2):**

1. Docker Desktop → Settings → General → *Use the WSL 2 based engine*
2. Settings → Resources → *Enable GPU resource allocation* (или GPU support)
3. Перезапустить Docker Desktop
4. Запускать `docker compose` из той же среды, где установлен Docker Desktop

**Docker CE внутри WSL Ubuntu:**

```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg

curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo service docker restart   # или: sudo systemctl restart docker
```

После настройки:

```bash
docker run --rm --gpus all nvidia/cuda:12.0.0-base-ubuntu22.04 nvidia-smi
docker compose up --build ocr-service
```

Проверка (первый старт может занять несколько минут):

```bash
curl http://localhost:8090/health
docker compose logs -f ocr-service
docker compose exec ocr-service nvidia-smi
```

## Переменные окружения

| Переменная | Описание |
|------------|----------|
| `BOT_TOKEN` | Токен Telegram-бота |
| `POSTGRES_DSN` | DSN PostgreSQL (`postgres:5432` внутри Docker) |
| `REDIS_DSN` | DSN Redis |
| `MINIO_ENDPOINT` | Адрес MinIO |
| `MINIO_ACCESS_KEY` | Ключ доступа MinIO |
| `MINIO_SECRET_KEY` | Секрет MinIO |
| `MINIO_BUCKET` | Имя bucket |
| `MINIO_SECURE` | `true` / `false` |
| `PROCESSING_WS_URL` | WebSocket URL processing-api |
| `BOT_DOWNLOAD_DIR` | Каталог загрузок бота |
| `SESSION_TTL_SECONDS` | TTL сессии (по умолчанию 900) |
| `HISTORY_DAYS` | Глубина истории (по умолчанию 30) |
| `MAX_PAGES` | Лимит страниц на документ (по умолчанию 50) |
| `SURYA_MODEL_CHECKPOINT` | Модель Surya OCR на HuggingFace (по умолчанию `datalab-to/surya-ocr-2`) |

## Маскирование PII

Операция `mask` находит и скрывает чувствительные данные regex-паттернами (ориентация на документы РФ):

- любая непрерывная последовательность из **9+ цифр** (ИНН, ОГРН, счета, карты и т.д.);
- числа с разделителями (пробел, дефис, точка), если в них **9+ цифр** (например КБК);
- телефоны (+7 / 8, а также `(495) 531-66-17` и другие городские форматы);
- email;
- CVV (только с контекстом: CVV/CVC/код);
- водительское удостоверение.

Для PDF и изображений маскирование применяется к текстовому слою и OCR-блокам (чёрные прямоугольники / redaction).

## WebSocket API обработки

Endpoint: `ws://processing-api:8080/ws/tasks`

### Запрос

```json
{
  "user_id": "uuid",
  "file_ids": ["file_id"],
  "operation": "mask",
  "target_format": null,
  "source_variant": null
}
```

Поля:
- `operation` — `ocr`, `mask` или `convert`;
- `target_format` — целевой формат для `convert`;
- `source_variant` — для `convert`: `original`, `transcript` или `masked`.

### Успешный ответ

```json
{
  "status": "ok",
  "results": [
    {
      "file_id": "file_id",
      "original_key": null,
      "transcript_key": "uuid/file_id/transcript.md",
      "masked_key": "uuid/file_id/masked.pdf",
      "converted_key": null,
      "output_name": "masked.pdf"
    }
  ]
}
```

### Ошибка

```json
{
  "status": "error",
  "message": "Описание ошибки",
  "results": []
}
```

## Ограничения

- Поддерживаемые форматы: PDF, изображения (png, jpg, jpeg), текстовые (txt, md, xml) и другие через OCR.
- Максимум `MAX_PAGES` (50 по умолчанию) страниц на документ.
- TTL сессии — 15 минут.
