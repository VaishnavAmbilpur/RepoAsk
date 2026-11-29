from pydantic import BaseModel, EmailStr


class UserCreate(BaseModel):
    email: str
    password: str
    role: str = "member"


class UserResponse(BaseModel):
    id: int
    email: str
    role: str

