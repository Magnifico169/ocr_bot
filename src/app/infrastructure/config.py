from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str

    postgres_dsn: str
    redis_dsn: str

    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str = "documents"
    minio_secure: bool = False

    processing_ws_url: str
    bot_download_dir: Path = Path("/tmp/bot_downloads")

    session_ttl_seconds: int = 900
    history_days: int = 30
    max_pages: int = 50

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")
