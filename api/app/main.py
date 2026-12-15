"""The MuleGraph API. Run it with: uvicorn api.app.main:app --reload"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="MuleGraph API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8080"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Health(BaseModel):
    status: str
    level: int | None


@app.get("/health")
def health() -> Health:
    # level is the active dataset. It stays null until the loader exists.
    return Health(status="ok", level=None)
