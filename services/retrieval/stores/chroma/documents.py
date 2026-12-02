"""Chroma 문서 조각 벡터 검색. 허용 문서 ∩ 발행일 ≤ as_of 안에서만 찾는다.
이 서비스는 임베딩 모델을 두지 않는다. 질의 벡터는 부르는 쪽(agent)이 적재 때와 같은 모델로 만들어 넘긴다."""
from __future__ import annotations

import threading
from datetime import date
from typing import Any
from urllib.parse import urlparse

from config import Settings
from errors import DocumentsUnavailable, InvalidQuery
from stores.companies import corp_code_of

COLLECTION = "documents"


class DocumentStore:
    def __init__(self, settings: Settings) -> None:
        self._url = settings.chroma_url
        self._path = settings.chroma_local_path
        self._collection = None
        self._lock = threading.Lock()

    def search(
        self,
        query_embedding: list[float],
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
        collection = self._open()
        try:
            got = collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k,
                where={"$and": where},
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            if "dimension" in str(e).lower():
                raise InvalidQuery("질의 벡터의 차원이 적재본과 다릅니다. 적재 때와 같은 모델로 만드세요.") from e
            raise DocumentsUnavailable("문서 검색 저장소를 읽지 못했습니다.") from e
        return [
            _hit(text, meta, 1 - dist)
            for text, meta, dist in zip(
                got["documents"][0], got["metadatas"][0], got["distances"][0]
            )
        ]

    def _open(self):
        with self._lock:
            if self._collection is None:
                try:
                    self._collection = self._client().get_collection(COLLECTION)
                except DocumentsUnavailable:
                    raise
                except Exception as e:
                    raise DocumentsUnavailable("문서 검색 저장소를 열지 못했습니다.") from e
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
        "cite": f"[doc:{m['document_version_id']}]",
    }
