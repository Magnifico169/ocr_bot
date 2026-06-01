from pydantic import BaseModel, Field


class TaskRequest(BaseModel):
    user_id: str
    file_ids: list[str] = Field(min_length=1)
    operation: str
    target_format: str | None = None
    source_variant: str | None = None


class TaskResult(BaseModel):
    file_id: str
    original_key: str | None = None
    transcript_key: str | None = None
    masked_key: str | None = None
    converted_key: str | None = None
    output_name: str | None = None


class TaskResponse(BaseModel):
    status: str
    results: list[TaskResult] = []
    message: str | None = None
