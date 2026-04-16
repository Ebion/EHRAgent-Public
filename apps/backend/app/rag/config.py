from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_index_dir() -> Path:
    """faiss_index/ sits alongside requirements.txt at the backend root."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "requirements.txt").exists():
            return parent / "faiss_index"
    return Path("faiss_index")


def _default_pdf_dir() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "data_rag").exists():
            return parent / "data_rag"
        if (parent.parent / "data_rag").exists():
            return parent.parent / "data_rag"
    return Path("data_rag")


class RagSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", extra="ignore")

    index_dir: Path = _default_index_dir()
    pdf_dir: Path = _default_pdf_dir()
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = 300  # smaller = more focused embeddings for specific facts
    chunk_overlap: int = 50  # enough to bridge a split recommendation row
    top_k: int = 8  # wider net so niche facts (trial names, cutoffs) are covered
    force_reindex: bool = False


rag_settings = RagSettings()
