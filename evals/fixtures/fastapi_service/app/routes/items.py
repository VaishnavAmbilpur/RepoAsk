from fastapi import APIRouter, Header, HTTPException
from app.models.item import ItemCreate, ItemResponse
from app.services.auth import verify_token

router = APIRouter()


@router.get("/")
def list_items():
    return {"items": []}


@router.post("/", response_model=ItemResponse)
def create_item(payload: ItemCreate, authorization: str = Header(default="")):
    user = verify_token(authorization.replace("Bearer ", ""))
    if not user:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return ItemResponse(id=1, title=payload.title, owner_id=1)

