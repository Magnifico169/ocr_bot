# Telegram Clean Document Bot

Полная реализация Telegram-бота по Clean Architecture.

Бот отвечает только за Telegram-сценарии:
- идентификация пользователя по `telegram_id`;
- создание/получение UUID пользователя в PostgreSQL;
- загрузка файлов в MinIO;
- Redis-сессия с TTL 15 минут;
- список документов с LRU-сортировкой;
- мультивыбор документов;
- запуск операций `mask`, `ocr`, `convert` через внешний WebSocket API;
- история документов за месяц;
- скачивание исходника, расшифровки и маскированной версии;
- удаление документов.

Бот не реализует OCR, маскирование и конвертацию. Эти операции вынесены в отдельный сервис обработки.

## Запуск

```bash
cp .env.example .env
# заполнить BOT_TOKEN
docker compose up --build
```

## WebSocket-контракт внешнего API обработки

Запрос:

```json
{
  "user_id": "uuid",
  "file_ids": ["file_id"],
  "operation": "mask",
  "target_format": null
}
```

Ответ:

```json
{
  "status": "ok",
  "results": [
    {
      "file_id": "file_id",
      "transcript_key": "uuid/file_id/transcript.md",
      "masked_key": "uuid/file_id/masked.pdf",
      "converted_key": null,
      "output_name": "masked.pdf"
    }
  ]
}
```
