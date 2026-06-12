from typing import Optional

from pydantic import BaseModel, Field


class UploadRequest(BaseModel):
    doc_id: Optional[str] = None
    text: str


class UploadResponse(BaseModel):
    status: str
    doc_id: Optional[str] = None
    chunks: int


class UploadTextRequest(BaseModel):
    doc_id: Optional[str] = None
    path: Optional[str] = None


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    answer: str
    sources: list[str] = Field(default_factory=list)


class EvaluateRequest(BaseModel):
    document_received: Optional[bool] = False
