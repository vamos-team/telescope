"""Chroma 문서 조각 검색. 허용 문서 ∩ 발행일 ≤ as_of 안의 조각만 꺼내 글자 bigram BM25로 순위를 매긴다.
적재본은 kf_deberta 벡터만 있고 질의를 임베딩할 모델이 이 서비스에 없어 벡터 검색은 하지 않는다."""
from __future__ import annotations

import threading
from datetime import date
from typing import Any
from urllib.parse import urlparse

from config import Settings
from errors import DocumentsUnavailable
from stores.companies import corp_code_of
from stores.text import BM25, bigrams

COLLECTION = "documents"


class DocumentStore:
    def __init__(self, settings: Settings) -> None:
        self._url = settings.chroma_url
        self._path = settings.chroma_local_path
        self._collection = None
        self._lock = threading.Lock()

    def search(
        self,
        query: str,
        allowed: tuple[str, ...],
        as_of: date,
        top_k: int,
        corp_code: str | None = None,
    ) -> list[dict[str, Any]]:
        if not allowed:
            return []
        where = [
            {"document_version_id": {"$in": list(allowed)}},
            {"published_date": {"$lte": int(as_of.strftime("%Y%m%d"))}},
            {"parse_error": ""},
        ]
        if corp_code:
            where.append({"corp_code": corp_code_of(corp_code) or corp_code})
        try:
            got = self._open().get(
                where={"$and": where}, include=["documents", "metadatas"]
            )
        except DocumentsUnavailable:
            raise
        except Exception as e:
            raise DocumentsUnavailable("문서 검색 저장소를 읽지 못했습니다.") from e

        texts, metas = got["documents"] or [], got["metadatas"] or []
        q = bigrams(query)
        scores = BM25([bigrams(t) for t in texts]).scores(q)
        ranked = sorted(
            (i for i, s in enumerate(scores) if s > 0), key=lambda i: -scores[i]
        )
        return [_hit(texts[i], metas[i], scores[i]) for i in ranked[:top_k]]

    def _open(self):
        with self._lock:
            if self._collection is None:
                self._collection = self._client().get_collection(COLLECTION)
            return self._collection

    def _client(self):
        import chromadb

        if self._path:
            return chromadb.PersistentClient(path=self._path)
        if not self._url:
            raise DocumentsUnavailable("문서 검색 저장소(CHROMA_URL)가 설정되지 않았습니다.")
        u = urlparse(self._url)
        return chromadb.HttpClient(
            host=u.hostname, port=u.port or 8000, ssl=u.scheme == "https"
        )


def _hit(text: str, m: dict[str, Any], score: float) -> dict[str, Any]:
    d = str(m["published_date"])
    return {
        "document_version_id": m["document_version_id"],
        "document_key": m.get("document_key"),
        "company": m.get("company"),
        "doc_type": m.get("doc_type"),
        "period": m.get("period"),
        "published_date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
        "page": m.get("page") or None,
        "section": m.get("section") or None,
        "text": text,
        "score": round(score, 4),
        "cite": f"[doc:{m['document_version_id']}#p{m.get('page') or 0}]",
    }
