from pydantic import BaseModel


class CreateSchoolRequest(BaseModel):
    name: str


class CreateSchoolResponse(BaseModel):
    id: str
    name: str
