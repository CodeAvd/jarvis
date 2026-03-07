from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import get_settings
from .db_sqlite import SQLiteStore
from .memory_vector import MemoryVectorStore
from .services.status_service import StatusService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    store = SQLiteStore(settings.sqlite_path)
    app.state.settings = settings
    app.state.store = store
    app.state.status_service = StatusService(
        settings=settings,
        store=store,
        vector_store=MemoryVectorStore(settings),
    )
    yield


app = FastAPI(title="Jarvis v1", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, object]:
    return app.state.status_service.snapshot()


def run() -> None:
    import uvicorn

    uvicorn.run("jarvis.main:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    run()
