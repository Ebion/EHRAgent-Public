"""Build (or load) the vector index from PDF files in data_rag/.

Run once at startup; subsequent boots load the persisted JSON in milliseconds.
Force a rebuild by setting RAG_FORCE_REINDEX=true or deleting faiss_index/.
"""

from __future__ import annotations

import logging
from pathlib import Path

from haystack import Document
from haystack.components.converters import PyPDFToDocument
from haystack.components.preprocessors import DocumentSplitter
from haystack.components.embedders import SentenceTransformersDocumentEmbedder

from app.rag.config import rag_settings
from app.rag.store import index_exists, new_store, save_store

logger = logging.getLogger(__name__)


def _ingest_pdfs(pdf_dir: Path) -> list[Document]:
    """Load PDFs and merge all pages per file into one Document.

    PyPDFToDocument emits one Document per page. If we chunk those directly,
    a recommendation table that spans two pages is split before chunking starts
    and the header row ends up in a different chunk from the data rows.
    Merging first lets the splitter work across page boundaries.
    """
    pdf_files = sorted(pdf_dir.glob("*.pdf"))
    if not pdf_files:
        logger.warning("RAG: no PDF files found in %s", pdf_dir)
        return []

    converter = PyPDFToDocument()
    merged: list[Document] = []
    for pdf_path in pdf_files:
        logger.info("RAG: converting %s", pdf_path.name)
        result = converter.run(sources=[pdf_path])
        pages: list[Document] = result["documents"]
        # Merge all pages into a single document so cross-page tables stay together.
        combined_text = "\n".join(p.content for p in pages if p.content)
        merged.append(Document(content=combined_text, meta={"source": pdf_path.name}))
        logger.info("RAG: merged %d pages from %s", len(pages), pdf_path.name)

    logger.info("RAG: loaded %d PDF(s) as merged documents", len(merged))
    return merged


def _chunk_documents(docs: list[Document]) -> list[Document]:
    """Split merged documents into overlapping chunks.

    split_by='sentence' keeps sentences intact (avoids mid-sentence breaks
    inside table cells), while split_length/overlap are in sentence units.
    We fall back to word-based splitting so the sizes stay predictable.
    """
    splitter = DocumentSplitter(
        split_by="word",
        split_length=rag_settings.chunk_size,
        split_overlap=rag_settings.chunk_overlap,
        split_threshold=10,  # don't emit tiny trailing chunks
    )
    result = splitter.run(documents=docs)
    chunks = result["documents"]
    # Propagate source metadata that may be dropped by the splitter.
    for chunk in chunks:
        if "source" not in chunk.meta and docs:
            chunk.meta["source"] = docs[0].meta.get("source", "unknown")
    logger.info(
        "RAG: split into %d chunks (size=%d words, overlap=%d)",
        len(chunks),
        rag_settings.chunk_size,
        rag_settings.chunk_overlap,
    )
    return chunks


def _embed_documents(chunks: list[Document]) -> list[Document]:
    embedder = SentenceTransformersDocumentEmbedder(
        model=rag_settings.embedding_model,
        progress_bar=True,
    )
    embedder.warm_up()
    result = embedder.run(documents=chunks)
    return result["documents"]


def build_index_if_needed() -> None:
    """Entry point called from app startup."""
    index_dir = rag_settings.index_dir

    if not rag_settings.force_reindex and index_exists(index_dir):
        logger.info("RAG: index already exists at %s — skipping build", index_dir)
        return

    logger.info("RAG: building index from PDFs in %s", rag_settings.pdf_dir)

    docs = _ingest_pdfs(rag_settings.pdf_dir)
    if not docs:
        logger.warning("RAG: no documents ingested — index not built")
        return

    chunks = _chunk_documents(docs)
    embedded = _embed_documents(chunks)

    store = new_store()
    store.write_documents(embedded)
    save_store(store, index_dir)

    logger.info("RAG: index built and saved (%d chunks)", len(embedded))
