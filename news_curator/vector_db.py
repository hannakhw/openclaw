"""ChromaDB 벡터 DB 모듈 — 의미 기반 기사 검색"""

import json
from pathlib import Path
from typing import List, Dict, Optional

from . import db

CHROMA_DIR = Path(__file__).parent / "chroma_db"
COLLECTION_NAME = "news_articles"
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

# 지연 로딩용 전역 변수
_client = None
_collection = None
_embedding_fn = None


def _get_embedding_fn():
    """SentenceTransformer 임베딩 함수 (지연 로딩)"""
    global _embedding_fn
    if _embedding_fn is None:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        _embedding_fn = SentenceTransformerEmbeddingFunction(model_name=MODEL_NAME)
    return _embedding_fn


def init_chroma():
    """ChromaDB 초기화 + 컬렉션 반환"""
    global _client, _collection

    if _collection is not None:
        return _collection

    import chromadb

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    _client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    _collection = _client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=_get_embedding_fn(),
        metadata={"hnsw:space": "cosine"},
    )
    return _collection


def _build_document_text(article: Dict) -> str:
    """기사 데이터로 임베딩 대상 텍스트 구성"""
    parts = []

    title = article.get("title", "")
    if title:
        parts.append(title)

    # approval_keywords
    keywords = article.get("approval_keywords")
    if keywords:
        if isinstance(keywords, str):
            try:
                keywords = json.loads(keywords)
            except (json.JSONDecodeError, TypeError):
                keywords = []
        if isinstance(keywords, list):
            parts.append(" ".join(keywords))

    # JSON 메타데이터에서 요약 읽기
    json_path_str = article.get("json_path", "")
    if json_path_str:
        project_root = Path(__file__).parent.parent
        json_path = project_root / json_path_str
        if json_path.exists():
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                summary = meta.get("요약", "")
                if summary:
                    parts.append(summary)
            except (json.JSONDecodeError, Exception):
                pass

    # 리서치 로그에서 주요 내용 추출
    research_path_str = article.get("research_log_path", "")
    if research_path_str:
        project_root = Path(__file__).parent.parent
        research_path = project_root / research_path_str
        if research_path.exists():
            try:
                with open(research_path, "r", encoding="utf-8") as f:
                    research = json.load(f)
                # 주요 수치 포함
                key_data = research.get("key_data", research.get("key_numbers", []))
                if isinstance(key_data, list):
                    parts.extend(str(d) for d in key_data[:5])
                # 주요 인용구
                quotes = research.get("quotes", [])
                if isinstance(quotes, list):
                    parts.extend(str(q) for q in quotes[:3])
            except (json.JSONDecodeError, Exception):
                pass

    category = article.get("evaluated_category") or article.get("category", "")
    if category:
        parts.append(category)

    return " ".join(parts)


def _build_metadata(article: Dict) -> Dict:
    """ChromaDB 메타데이터 구성 (문자열 값만 허용)"""
    return {
        "article_id": article.get("id", ""),
        "status": article.get("status", ""),
        "category": article.get("evaluated_category") or article.get("category", ""),
        "collected_at": (article.get("collected_at") or "")[:10],
        "title": (article.get("title") or "")[:200],
    }


def index_article(article_id: str) -> bool:
    """단건 기사 인덱싱: SQLite에서 읽어 → 임베딩 → ChromaDB 저장"""
    article = db.get_article_full(article_id)
    if not article:
        return False

    doc_text = _build_document_text(article)
    if not doc_text.strip():
        return False

    collection = init_chroma()
    metadata = _build_metadata(article)

    collection.upsert(
        ids=[article_id],
        documents=[doc_text],
        metadatas=[metadata],
    )
    return True


def index_all(status_filter: Optional[str] = None) -> Dict:
    """기존 기사 전체 인덱싱"""
    collection = init_chroma()

    articles = db.get_all_articles(status=status_filter, limit=9999)
    indexed = 0
    skipped = 0

    for article in articles:
        aid = article.get("id", "")
        if not aid:
            skipped += 1
            continue

        full = db.get_article_full(aid)
        if not full:
            skipped += 1
            continue

        doc_text = _build_document_text(full)
        if not doc_text.strip():
            skipped += 1
            continue

        metadata = _build_metadata(full)
        collection.upsert(
            ids=[aid],
            documents=[doc_text],
            metadatas=[metadata],
        )
        indexed += 1

    return {"indexed": indexed, "skipped": skipped, "total": len(articles)}


def search(query: str, n: int = 5) -> List[Dict]:
    """의미 검색 → 결과 목록 반환"""
    collection = init_chroma()

    results = collection.query(
        query_texts=[query],
        n_results=min(n, collection.count() or 1),
        include=["metadatas", "distances", "documents"],
    )

    items = []
    if not results or not results["ids"] or not results["ids"][0]:
        return items

    for i, aid in enumerate(results["ids"][0]):
        distance = results["distances"][0][i] if results["distances"] else None
        metadata = results["metadatas"][0][i] if results["metadatas"] else {}
        similarity = round(1 - distance, 4) if distance is not None else None

        items.append({
            "article_id": aid,
            "title": metadata.get("title", ""),
            "category": metadata.get("category", ""),
            "status": metadata.get("status", ""),
            "collected_at": metadata.get("collected_at", ""),
            "similarity": similarity,
        })

    return items


def find_similar(article_id: str, n: int = 5) -> List[Dict]:
    """특정 기사와 유사한 기사 검색"""
    collection = init_chroma()

    # 해당 기사의 문서 텍스트 가져오기
    try:
        existing = collection.get(ids=[article_id], include=["documents"])
    except Exception:
        return []

    if not existing or not existing["documents"] or not existing["documents"][0]:
        return []

    doc_text = existing["documents"][0]

    # 자기 자신 제외를 위해 n+1개 검색
    results = collection.query(
        query_texts=[doc_text],
        n_results=min(n + 1, collection.count() or 1),
        include=["metadatas", "distances"],
    )

    items = []
    if not results or not results["ids"] or not results["ids"][0]:
        return items

    for i, aid in enumerate(results["ids"][0]):
        if aid == article_id:
            continue
        distance = results["distances"][0][i] if results["distances"] else None
        metadata = results["metadatas"][0][i] if results["metadatas"] else {}
        similarity = round(1 - distance, 4) if distance is not None else None

        items.append({
            "article_id": aid,
            "title": metadata.get("title", ""),
            "category": metadata.get("category", ""),
            "status": metadata.get("status", ""),
            "collected_at": metadata.get("collected_at", ""),
            "similarity": similarity,
        })

    return items[:n]


def get_index_stats() -> Dict:
    """인덱싱 현황 통계"""
    collection = init_chroma()
    db_stats = db.get_stats()

    return {
        "indexed": collection.count(),
        "db_total": db_stats.get("total", 0),
    }
