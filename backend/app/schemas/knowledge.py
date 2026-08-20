from pydantic import BaseModel


class CreateKnowledgeEntryRequest(BaseModel):
    title: str
    content: str


class KnowledgeEntryResponse(BaseModel):
    id: str
    school_id: str
    title: str
    content: str
