from pydantic import BaseModel


class ItemCreate(BaseModel):
    title: str
    description: str = ""


class ItemResponse(BaseModel):
    id: int
    title: str
    owner_id: int

