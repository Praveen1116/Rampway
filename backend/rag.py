"""Hybrid RAG module using Qdrant (HNSW + BM25 via RRF), fastembed, and pypdf."""

import os
import re
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastembed import SparseTextEmbedding, TextEmbedding
from pypdf import PdfReader
from qdrant_client import QdrantClient, models

load_dotenv()

COLLECTION_NAME = "rampway_policies"
DENSE_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
DENSE_DIM = 384
SPARSE_MODEL_NAME = "Qdrant/bm25"

_REPO_ROOT = Path(__file__).resolve().parent.parent
_LOCAL_STORAGE_PATH = _REPO_ROOT / "qdrant_storage"

_client_cache: tuple[QdrantClient, str] | None = None
_dense_model: TextEmbedding | None = None
_sparse_model: SparseTextEmbedding | None = None


def get_qdrant_client() -> tuple[QdrantClient, str]:
    """Connect to Qdrant server (true HNSW), falling back to local disk mode if unreachable."""
    global _client_cache
    if _client_cache is not None:
        return _client_cache

    url = (os.getenv("QDRANT_URL") or "http://localhost:6333").strip()
    api_key = (os.getenv("QDRANT_API_KEY") or "").strip() or None

    try:
        server_client = QdrantClient(url=url, api_key=api_key, timeout=3.0)
        server_client.get_collections()
        _client_cache = (server_client, "server_hnsw")
        return _client_cache
    except Exception:
        _LOCAL_STORAGE_PATH.mkdir(parents=True, exist_ok=True)
        local_client = QdrantClient(path=str(_LOCAL_STORAGE_PATH))
        _client_cache = (local_client, "local_fallback")
        return _client_cache


def _get_dense_model() -> TextEmbedding:
    global _dense_model
    if _dense_model is None:
        _dense_model = TextEmbedding(model_name=DENSE_MODEL_NAME)
    return _dense_model


def get_dense_model() -> TextEmbedding:
    """Expose the cached local FastEmbed dense model for reuse (e.g. injection guard)."""
    return _get_dense_model()


def _get_sparse_model() -> SparseTextEmbedding:
    global _sparse_model
    if _sparse_model is None:
        _sparse_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)
    return _sparse_model


def _ensure_collection(client: QdrantClient, mode: str) -> None:
    if not client.collection_exists(COLLECTION_NAME):
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config={
                "dense": models.VectorParams(size=DENSE_DIM, distance=models.Distance.COSINE),
            },
            sparse_vectors_config={
                "sparse": models.SparseVectorParams(modifier=models.Modifier.IDF),
            },
        )
    if mode == "server_hnsw":
        try:
            client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name="source_file",
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
        except Exception:
            pass


def _chunk_text(text: str, chunk_size: int = 600, overlap: int = 100) -> list[str]:
    """Split text into overlapping chunks on paragraph/line/word boundaries.

    Never slices strings by raw character index, so words, emails, and URLs stay intact.
    """
    normalized = re.sub(r"[ \t]+", " ", text)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    if not normalized:
        return []
    if len(normalized) <= chunk_size:
        return [normalized]

    # Build atomic units: prefer whole paragraphs/lines, fall back to whole words only for very long lines
    units: list[str] = []
    for para in normalized.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        for line in para.split("\n"):
            line = line.strip()
            if not line:
                continue
            if len(line) <= chunk_size:
                units.append(line)
            else:
                buf = ""
                for word in line.split():
                    candidate = f"{buf} {word}".strip() if buf else word
                    if buf and len(candidate) > chunk_size:
                        units.append(buf)
                        buf = word
                    else:
                        buf = candidate
                if buf:
                    units.append(buf)

    if not units:
        return []

    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0

    for unit in units:
        add_len = len(unit) + (1 if cur else 0)
        if cur and cur_len + add_len > chunk_size:
            chunks.append("\n".join(cur))
            # Carry trailing whole units up to ~overlap chars
            ov: list[str] = []
            ov_len = 0
            for prev in reversed(cur):
                prev_len = len(prev) + (1 if ov else 0)
                if ov and ov_len + prev_len > overlap:
                    break
                ov.insert(0, prev)
                ov_len += prev_len
                if ov_len >= overlap:
                    break
            cur = ov
            cur_len = ov_len
        cur.append(unit)
        cur_len += len(unit) + (1 if len(cur) > 1 else 0)

    if cur:
        chunks.append("\n".join(cur))

    return chunks


def _deterministic_id(source_file: str, page: int, chunk_index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"rampway:{source_file}:p{page}:c{chunk_index}"))


def index_policy_pdfs(docs_dir: str = "docs", recreate: bool = False) -> dict[str, Any]:
    """Extract, chunk, embed, and upsert all PDFs in docs_dir idempotently.

    When recreate=True, drops and rebuilds the collection so stale chunks are removed.
    """
    target_dir = Path(docs_dir)
    if not target_dir.is_absolute() and not target_dir.exists():
        target_dir = _REPO_ROOT / docs_dir

    pdf_files = sorted(target_dir.glob("*.pdf"))
    client, mode = get_qdrant_client()
    if recreate and client.collection_exists(COLLECTION_NAME):
        client.delete_collection(collection_name=COLLECTION_NAME)
    _ensure_collection(client, mode)

    records: list[dict[str, Any]] = []
    for pdf_path in pdf_files:
        reader = PdfReader(str(pdf_path))
        for page_num, page in enumerate(reader.pages, start=1):
            raw_text = page.extract_text() or ""
            for chunk_idx, chunk in enumerate(_chunk_text(raw_text)):
                records.append(
                    {
                        "id": _deterministic_id(pdf_path.name, page_num, chunk_idx),
                        "source_file": pdf_path.name,
                        "page": page_num,
                        "chunk_index": chunk_idx,
                        "text": chunk,
                    }
                )

    if records:
        texts = [r["text"] for r in records]
        dense_vectors = list(_get_dense_model().embed(texts))
        sparse_vectors = list(_get_sparse_model().embed(texts))

        points = [
            models.PointStruct(
                id=rec["id"],
                vector={
                    "dense": d_vec.tolist(),
                    "sparse": models.SparseVector(
                        indices=s_vec.indices.tolist(),
                        values=s_vec.values.tolist(),
                    ),
                },
                payload={
                    "source_file": rec["source_file"],
                    "page": rec["page"],
                    "chunk_index": rec["chunk_index"],
                    "text": rec["text"],
                },
            )
            for rec, d_vec, s_vec in zip(records, dense_vectors, sparse_vectors)
        ]
        client.upsert(collection_name=COLLECTION_NAME, points=points)

    total_points = client.count(collection_name=COLLECTION_NAME, exact=True).count
    return {
        "mode": mode,
        "files_indexed": len(pdf_files),
        "chunks_indexed": len(records),
        "total_points": total_points,
    }


def hybrid_search(
    query: str,
    limit: int = 4,
    source_file: str | None = None,
) -> list[dict[str, Any]]:
    """Run hybrid BM25 + dense semantic search fused via Reciprocal Rank Fusion (RRF)."""
    q = query.strip()
    if not q:
        return []

    client, mode = get_qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return []

    dense_q = next(iter(_get_dense_model().embed([q]))).tolist()
    sparse_q_raw = next(iter(_get_sparse_model().embed([q])))
    sparse_q = models.SparseVector(
        indices=sparse_q_raw.indices.tolist(),
        values=sparse_q_raw.values.tolist(),
    )

    query_filter = None
    if source_file:
        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="source_file",
                    match=models.MatchValue(value=source_file),
                )
            ]
        )

    prefetch_limit = max(limit * 3, 8)
    response = client.query_points(
        collection_name=COLLECTION_NAME,
        prefetch=[
            models.Prefetch(
                query=sparse_q,
                using="sparse",
                limit=prefetch_limit,
                filter=query_filter,
            ),
            models.Prefetch(
                query=dense_q,
                using="dense",
                limit=prefetch_limit,
                filter=query_filter,
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=limit,
        with_payload=True,
    )

    hits: list[dict[str, Any]] = []
    for pt in response.points:
        payload = pt.payload or {}
        hits.append(
            {
                "text": str(payload.get("text", "")),
                "source_file": str(payload.get("source_file", "")),
                "page": int(payload.get("page", 1)),
                "score": round(float(pt.score), 4),
                "mode": mode,
            }
        )
    return hits


if __name__ == "__main__":
    run1 = index_policy_pdfs(recreate=True)
    run2 = index_policy_pdfs(recreate=False)
    print(f"Index run 1: {run1}")
    print(f"Index run 2: {run2}")
    assert run1["total_points"] == run2["total_points"], "Indexing is not idempotent!"
    assert run1["files_indexed"] == 5, f"Expected 5 PDFs, got {run1['files_indexed']}"

    test_queries = [
        "POSH IC reporting email",
        "how do Snapdeal Unicommerce and Stellaro connect",
    ]
    for query in test_queries:
        print(f"\nQuery: {query!r}")
        results = hybrid_search(query, limit=2)
        for rank, hit in enumerate(results, start=1):
            snippet = hit["text"].replace("\n", " ")[:140]
            print(
                f"  {rank}. [{hit['mode']}] {hit['source_file']} (p.{hit['page']}) "
                f"score={hit['score']} | {snippet}..."
            )

    filtered = hybrid_search("POSH", limit=2, source_file="05_support_directory.pdf")
    assert all(h["source_file"] == "05_support_directory.pdf" for h in filtered)
    print(f"\nFiltered check (05_support_directory.pdf): {len(filtered)} hit(s) OK")

