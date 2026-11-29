from fastapi import APIRouter, HTTPException
from app.models.user import UserCreate, UserResponse
from app.services.auth import hash_password

router = APIRouter()


@router.get("/")
def list_users():
    return {"users": []}


@router.post("/", response_model=UserResponse)
def create_user(payload: UserCreate):
    pw_hash = hash_password(payload.password)
    if not pw_hash:
        raise HTTPException(status_code=400, detail="Invalid password")
    return UserResponse(id=1, email=payload.email, role=payload.role)

