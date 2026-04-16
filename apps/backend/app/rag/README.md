# RAG — Guideline Search Pipeline

This package implements the semantic retrieval pipeline that powers the `search_guidelines` tool. It indexes clinical guideline PDFs at startup and retrieves relevant excerpts at query time using dense vector search.

---

## Architecture

```
startup
  │
  ▼
indexer.py ──► _ingest_pdfs()       PyPDFToDocument: PDF → pages
            ──► _chunk_documents()  DocumentSplitter: merge-then-split
            ──► _embed_documents()  SentenceTransformersDocumentEmbedder
            ──► store.py            Serialise to faiss_index/document_store.json

query time
  │
  ▼
pipeline.py ──► _get_embedder()     SentenceTransformersTextEmbedder (cached)
             ──► _get_store()       load InMemoryDocumentStore (cached)
             ──► retrieve_and_format()
                    embed query → InMemoryEmbeddingRetriever → top-k chunks
                    → "[Guideline Excerpts]\nExcerpt 1 (source.pdf, p. X): ..."
```

---

## Files

| File | Responsibility |
|------|---------------|
| `config.py` | `RagSettings` — all tuneable parameters, read from `RAG_*` env vars |
| `indexer.py` | One-time index build: ingest PDFs → chunk → embed → persist |
| `pipeline.py` | Query-time: embed query → retrieve top-k → return formatted citation block |
| `store.py` | Thin helpers to serialise/deserialise `InMemoryDocumentStore` to JSON |

---

## Architectural decisions

### InMemoryDocumentStore instead of FAISS

`haystack-ai` ships with `InMemoryDocumentStore` out of the box. FAISS requires `faiss-haystack`, a separate package with native binaries that can be difficult to install in CI and slim Docker images. For a corpus of one or two PDFs (~hundreds of chunks) the in-memory store is functionally equivalent — similarity search over a few hundred vectors is instantaneous.

The store is persisted to `faiss_index/document_store.json` so it survives restarts without rebuilding.

### Merge pages before chunking

`PyPDFToDocument` emits one `Document` per PDF page. If chunking is applied directly, a recommendation table that spans two pages gets split at the page boundary — the header row lands in one chunk, the data rows in the next. By merging all pages of a PDF into a single document first, `DocumentSplitter` can work across page boundaries and keep tables intact.

### Chunk size: 300 words, overlap: 50

Larger chunks (tested at 1000 words) produce embeddings that are too generic — a 1000-word chunk covering an entire section will semantically resemble many different queries, not the specific fact it contains. 300-word chunks stay topically focused. 50-word overlap ensures a recommendation that falls near a boundary appears fully in at least one chunk.

### top_k = 8

Wider retrieval casts a larger net for niche facts (specific numeric thresholds, drug trial names, footnote-level details) that may not be the single most similar chunk but still appear in the top 8.

### Embedder: all-MiniLM-L6-v2

384-dimensional model. Runs on CPU without GPU. Sufficient quality for domain-specific retrieval within a focused PDF corpus. The same model is used for both document embedding (index time) and query embedding (query time) — this is required for cosine similarity to be meaningful.

---

## Index lifecycle

| Event | Behaviour |
|-------|-----------|
| First startup | Index built automatically; takes ~10–30 s per PDF |
| Subsequent startups | Index loaded from JSON; takes < 1 s |
| PDF added/updated | Set `RAG_FORCE_REINDEX=true` or delete `faiss_index/` |
| Config changed (chunk size, model) | Delete `faiss_index/` to force rebuild |

```bash
# Force rebuild via env var
RAG_FORCE_REINDEX=true uvicorn app.main:app --reload --port 8000

# Force rebuild by deleting the index
rm -rf apps/backend/faiss_index/
```

---

## Configuration

All settings are in `config.py` and can be overridden with `RAG_*` environment variables.

| Variable | Default | Description |
|----------|---------|-------------|
| `RAG_INDEX_DIR` | `./faiss_index` | Directory for the persisted `document_store.json` |
| `RAG_PDF_DIR` | auto-detected `data_rag/` | Source PDF directory (walks up from `config.py` to find it) |
| `RAG_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Model name (must match at index and query time) |
| `RAG_CHUNK_SIZE` | `300` | Words per chunk |
| `RAG_CHUNK_OVERLAP` | `50` | Overlap words between adjacent chunks |
| `RAG_TOP_K` | `8` | Number of chunks returned per query |
| `RAG_FORCE_REINDEX` | `false` | Re-index on startup even if the index already exists |

---

## Adding new guideline PDFs

1. Drop the PDF into `data_rag/` (repo root).
2. Delete `apps/backend/faiss_index/` or set `RAG_FORCE_REINDEX=true`.
3. Restart the backend — the new PDF is ingested and indexed automatically.
4. Add corresponding eval cases to `evals/rag_benchmark_mini_10.csv` or `rag_benchmark_full_100.csv`.

> **Note on benchmark accuracy:** Eval cases must match the content of the indexed PDFs. Facts from a 2023 guideline update will fail retrieval if only the 2021 PDF is indexed. Annotate such cases with `xfail` in the CSV until the newer document is added.

---

## Retrieval output format

`retrieve_and_format(query)` returns a plain string passed directly to the agent as a tool result:

```
[Guideline Excerpts]

Excerpt 1 (ehab368.pdf, p. 24):
<chunk text>

Excerpt 2 (ehab368.pdf, p. 11):
<chunk text>

...

[End Excerpts]
```

The agent cites the source and page number in its final answer. Page numbers are extracted from chunk metadata; they reflect the PDF's internal page count and may differ from the printed page numbers in the document.

---

## Logging

The pipeline logs at `INFO` level:

```
RAG: building index from PDFs in data_rag
RAG: converting ehab368.pdf
RAG: merged 98 pages from ehab368.pdf
RAG: split into 412 chunks (size=300 words, overlap=50)
RAG: index built and saved (412 chunks)

RAG: retrieved 8 chunks for query='HFrEF SGLT2i recommendation'
RAG: chunk 1 — ehab368.pdf p.21 — modulation of the renin-angiotensin...
```

Set the log level to `DEBUG` for full chunk content per query.
