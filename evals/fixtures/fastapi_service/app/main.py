from fastapi import FastAPI
from app.routes import users, items

app = FastAPI(title="TaskFlow API", version="0.1.0")
app.include_router(users.router, prefix="/api/users", tags=["users"])
app.include_router(items.router, prefix="/api/items", tags=["items"])


@app.get("/health")
def health():
    return {"status": "ok"}

