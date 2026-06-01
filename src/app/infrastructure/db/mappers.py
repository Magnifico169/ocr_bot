from app.domain.entities import Document, User
from app.infrastructure.db.models import DocumentModel, UserModel


def map_user(model: UserModel) -> User:
    return User(id=model.id, telegram_id=model.telegram_id, phone=model.phone)


def map_document(model: DocumentModel) -> Document:
    return Document(
        id=model.id,
        user_id=model.user_id,
        file_id=model.file_id,
        original_name=model.original_name,
        extension=model.extension,
        minio_original_key=model.minio_original_key,
        minio_transcript_key=model.minio_transcript_key,
        minio_masked_key=model.minio_masked_key,
        created_at=model.created_at,
        processed_at=model.processed_at,
        deleted_at=model.deleted_at,
    )
