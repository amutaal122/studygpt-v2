from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    extension: str
    size_bytes: int
    status: str
    error: str | None = None
    subject: str | None = None
    created_at: datetime


class UsageOut(BaseModel):
    plan: str
    tokens_used: int
    tokens_cap: int
    requests_today: int
    requests_cap: int
    max_file_mb: int
    max_documents: int
    features: list[str]
    own_keys: list[str] = []  # providers with a usable own key: requests then skip the caps
