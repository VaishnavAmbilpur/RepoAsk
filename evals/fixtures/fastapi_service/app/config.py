import os

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-key")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60
DATABASE_PATH = os.getenv("DATABASE_PATH", "taskflow.db")

