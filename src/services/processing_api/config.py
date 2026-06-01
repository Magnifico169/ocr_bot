from pydantic_settings import BaseSettings, SettingsConfigDict


class ProcessingSettings(BaseSettings):
    postgres_dsn: str
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str = "documents"
    minio_secure: bool = False
    ocr_service_url: str = "http://ocr-service:8090"
    max_pages: int = 50

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")
