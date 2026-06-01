import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from redis.asyncio import Redis

from app.infrastructure.config import Settings
from app.infrastructure.db.document_repository import SqlAlchemyDocumentRepository
from app.infrastructure.db.postgres import Postgres
from app.infrastructure.db.user_repository import SqlAlchemyUserRepository
from app.infrastructure.files.minio_storage import MinioObjectStorage
from app.infrastructure.processing.ws_processing_client import WsProcessingClient
from app.infrastructure.session.redis_session_repository import RedisSessionRepository
from app.presentation.telegram.di import Container
from app.presentation.telegram.middlewares.identity import IdentityMiddleware
from app.presentation.telegram.routers import actions, common, history, upload


async def main() -> None:
    logging.basicConfig(level=logging.INFO)

    settings = Settings()
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dispatcher = Dispatcher()

    postgres = await Postgres.create(settings.postgres_dsn)
    redis = Redis.from_url(settings.redis_dsn, decode_responses=True)

    container = Container(
        settings=settings,
        user_repo=SqlAlchemyUserRepository(postgres.session_factory),
        document_repo=SqlAlchemyDocumentRepository(postgres.session_factory),
        session_repo=RedisSessionRepository(redis, ttl_seconds=settings.session_ttl_seconds),
        object_storage=MinioObjectStorage(
            endpoint=settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            bucket=settings.minio_bucket,
            secure=settings.minio_secure,
        ),
        processing_client=WsProcessingClient(settings.processing_ws_url),
    )

    dispatcher.update.middleware(IdentityMiddleware(container.user_repo))
    dispatcher["container"] = container

    dispatcher.include_router(common.router)
    dispatcher.include_router(upload.router)
    dispatcher.include_router(actions.router)
    dispatcher.include_router(history.router)

    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()
        await redis.aclose()
        await postgres.close()


if __name__ == "__main__":
    asyncio.run(main())
