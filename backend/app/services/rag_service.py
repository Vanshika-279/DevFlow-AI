"""Project-scoped Retrieval-Augmented Generation (RAG) pipeline."""

from collections import Counter
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import DocumentChunk, ProjectDocument, RagQueryLog, Requirement, Bug

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{2,}")
_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "will", "shall", "should", "have", "has", "had", "not", "but", "can", "into",
    "about", "all", "any", "when", "where", "which", "their", "them", "been",
}


def chunk_text(text: str, chunk_size: int | None = None, overlap: int | None = None) -> list[str]:
    size = chunk_size or settings.RAG_CHUNK_SIZE
    ov = overlap or settings.RAG_CHUNK_OVERLAP
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= size:
        return [cleaned]
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        snippet = cleaned[start:end].strip()
        if snippet:
            chunks.append(snippet)
        if end >= len(cleaned):
            break
        start = max(start + 1, end - ov)
    return chunks


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text) if t.lower() not in _STOPWORDS]


def _local_sparse_embedding(text: str) -> dict[str, float]:
    """Deterministic L2-normalized term-frequency vector for zero-dependency local RAG."""
    tokens = _tokenize(text)
    if not tokens:
        return {}
    counts = Counter(tokens)
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: round(v / norm, 5) for k, v in counts.most_common(64)}


def _cosine_sparse(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    return sum(a[k] * b[k] for k in common)


def index_document(db: Session, document: ProjectDocument) -> int:
    """Chunk and index a project document strictly inside its project_id boundary."""
    db.query(DocumentChunk).filter(
        DocumentChunk.project_id == document.project_id,
        DocumentChunk.document_id == document.id,
    ).delete()

    chunks = chunk_text(document.content)
    for idx, content in enumerate(chunks):
        emb = _local_sparse_embedding(f"{document.title}\n{content}")
        db.add(
            DocumentChunk(
                project_id=document.project_id,
                document_id=document.id,
                source_type="document",
                source_ref=f"DOC:{document.title}",
                chunk_index=idx,
                content=content,
                embedding=[emb],
                embedding_model="local-tf-cosine-v1",
            )
        )
    document.indexed_for_rag = True
    db.flush()
    return len(chunks)


def index_project_artifacts(db: Session, project_id: str) -> int:
    """Re-index project requirements and bugs as retrievable RAG chunks."""
    db.query(DocumentChunk).filter(
        DocumentChunk.project_id == project_id,
        DocumentChunk.source_type.in_(["requirement", "bug"]),
    ).delete()
    added = 0
    for req in db.query(Requirement).filter(Requirement.project_id == project_id).all():
        text = f"{req.code} {req.title}\n{req.description}\nCriteria: {'; '.join(req.acceptance_criteria or [])}"
        db.add(
            DocumentChunk(
                project_id=project_id,
                document_id=None,
                source_type="requirement",
                source_ref=req.code,
                chunk_index=0,
                content=text,
                embedding=[_local_sparse_embedding(text)],
                embedding_model="local-tf-cosine-v1",
            )
        )
        added += 1
    for bug in db.query(Bug).filter(Bug.project_id == project_id).all():
        text = f"{bug.code} {bug.title}\n{bug.description}\nLogs: {bug.error_logs or ''}"
        db.add(
            DocumentChunk(
                project_id=project_id,
                document_id=None,
                source_type="bug",
                source_ref=bug.code,
                chunk_index=0,
                content=text,
                embedding=[_local_sparse_embedding(text)],
                embedding_model="local-tf-cosine-v1",
            )
        )
        added += 1
    db.flush()
    return added


def retrieve_context(
    db: Session, project_id: str, query: str, top_k: int | None = None
) -> list[dict[str, Any]]:
    """Retrieve top-K relevant context chunks scoped strictly to project_id."""
    k = top_k or settings.RAG_TOP_K
    q_vec = _local_sparse_embedding(query)
    candidates = db.query(DocumentChunk).filter(DocumentChunk.project_id == project_id).all()

    scored: list[tuple[float, DocumentChunk]] = []
    for ch in candidates:
        raw_emb = ch.embedding[0] if isinstance(ch.embedding, list) and ch.embedding else {}
        score = _cosine_sparse(q_vec, raw_emb if isinstance(raw_emb, dict) else {})
        if score > 0:
            scored.append((score, ch))

    scored.sort(key=lambda item: item[0], reverse=True)
    top = scored[:k]

    avg_score = round(sum(s for s, _ in top) / len(top), 4) if top else 0.0
    db.add(
        RagQueryLog(
            project_id=project_id,
            query=query[:500],
            top_k=k,
            avg_score=avg_score,
            chunk_ids=[ch.id for _, ch in top],
        )
    )
    db.flush()

    return [
        {
            "id": ch.id,
            "source_type": ch.source_type,
            "source_ref": ch.source_ref,
            "score": round(score, 4),
            "content": ch.content[:400],
        }
        for score, ch in top
    ]
