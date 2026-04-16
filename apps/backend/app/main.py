import logging
import sys
from fastapi import FastAPI

from app.api.routes_chat import router as chat_router
from app.infrastructure.ingest import ingest_all
from app.rag.indexer import build_index_if_needed
from app.core.config import settings

# uvicorn's dictConfig leaves the root logger at WARNING with no handlers.
# Force a StreamHandler on the root logger so app-level INFO logs appear.
_root = logging.getLogger()
_root.setLevel(logging.INFO)
if not _root.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    _root.addHandler(_h)


def create_app() -> FastAPI:
    app = FastAPI(title="EHRAgent Backend", version="0.1.0")
    app.include_router(chat_router)

    @app.on_event("startup")
    def _startup() -> None:
        logging.getLogger(__name__).info(
            "Settings loaded — model=%r  api_key_set=%s",
            settings.openai_model,
            bool(settings.openai_api_key),
        )
        # Ingest patient JSON into SQLite on startup (idempotent).
        ingest_all()
        # Build FAISS vector index from data_rag/ PDFs (skipped if already built).
        build_index_if_needed()

    return app


app = create_app()
