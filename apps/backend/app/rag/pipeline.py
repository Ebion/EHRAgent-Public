"""Query-time RAG pipeline: embed query → retrieval → formatted citation block."""

from __future__ import annotations

import logging
from functools import lru_cache

from haystack.components.embedders import SentenceTransformersTextEmbedder
from haystack.components.retrievers.in_memory import InMemoryEmbeddingRetriever
from haystack.document_stores.in_memory import InMemoryDocumentStore

from app.rag.config import rag_settings
from app.rag.store import index_exists, load_store

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _get_store() -> InMemoryDocumentStore | None:
    if not index_exists(rag_settings.index_dir):
        logger.warning(
            "RAG: index not found at %s — search_guidelines unavailable",
            rag_settings.index_dir,
        )
        return None
    return load_store(rag_settings.index_dir)


@lru_cache(maxsize=1)
def _get_embedder() -> SentenceTransformersTextEmbedder:
    embedder = SentenceTransformersTextEmbedder(model=rag_settings.embedding_model)
    embedder.warm_up()
    return embedder


def retrieve_and_format(query: str) -> str:
    """Embed the query, retrieve top-k chunks, return a formatted citation block."""
    store = _get_store()
    if store is None:
        return "Clinical guideline index not available. Please ensure the RAG index has been built."

    embedder = _get_embedder()
    query_result = embedder.run(text=query)
    query_embedding = query_result["embedding"]

    retriever = InMemoryEmbeddingRetriever(
        document_store=store, top_k=rag_settings.top_k
    )
    results = retriever.run(query_embedding=query_embedding)
    documents = results["documents"]

    if not documents:
        logger.warning("RAG: no documents retrieved for query=%r", query)
        return "No relevant guideline excerpts found for this query."

    logger.info("RAG: retrieved %d chunks for query=%r", len(documents), query)
    lines = ["[Guideline Excerpts]\n"]
    for i, doc in enumerate(documents, start=1):
        source = doc.meta.get("source", "unknown")
        page = doc.meta.get("page_number") or doc.meta.get("page") or "?"
        snippet = doc.content.strip()[:120].replace("\n", " ")
        logger.info("RAG: chunk %d — %s p.%s — %s…", i, source, page, snippet)
        lines.append(f"Excerpt {i} ({source}, p. {page}):")
        lines.append(doc.content.strip())
        lines.append("")

    lines.append("[End Excerpts]")
    return "\n".join(lines)
