"""Persistence helpers for the InMemoryDocumentStore.

Haystack's InMemoryDocumentStore is serialised to JSON so the index
survives process restarts without re-embedding on every boot.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from haystack.document_stores.in_memory import InMemoryDocumentStore

logger = logging.getLogger(__name__)

_STORE_FILE = "document_store.json"


def index_exists(index_dir: Path) -> bool:
    return (index_dir / _STORE_FILE).exists()


def new_store() -> InMemoryDocumentStore:
    return InMemoryDocumentStore()


def save_store(store: InMemoryDocumentStore, index_dir: Path) -> None:
    index_dir.mkdir(parents=True, exist_ok=True)
    path = index_dir / _STORE_FILE
    docs = store.filter_documents()
    serialised = [
        {"id": d.id, "content": d.content, "meta": d.meta, "embedding": d.embedding}
        for d in docs
    ]
    path.write_text(json.dumps(serialised, indent=2), encoding="utf-8")
    logger.info("RAG: saved %d documents to %s", len(serialised), path)


def load_store(index_dir: Path) -> InMemoryDocumentStore:
    from haystack.dataclasses import Document

    path = index_dir / _STORE_FILE
    logger.info("RAG: loading document store from %s", path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    docs = [
        Document(
            id=d["id"], content=d["content"], meta=d["meta"], embedding=d["embedding"]
        )
        for d in raw
    ]
    store = InMemoryDocumentStore()
    store.write_documents(docs)
    return store
