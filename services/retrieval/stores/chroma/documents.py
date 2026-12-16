"""Chroma 문서 조각 벡터 검색. 허용된 문서 내용 버전(doc_version) 안에서만 찾는다.
doc_version = {document_key}@{내용 지문}은 불변이라, 같은 버전이면 언제 읽어도 같은 조각이 나온다.
이 서비스는 임베딩 모델을 두지 않는다. 질의 벡터는 agent가 판의 모델(X-Scope-Embed)로 만들어 넘긴다."""
from __future__ import annotations

import threading
from datetime import date
from typing import Any
from urllib.parse import urlparse

from config import Settings
from errors import DocumentsUnavailable, EmbedMismatch, InvalidQuery, UnitNotFound
from stores.companies import corp_code_of

COLLECTION = "documents"
UNITS = "document_units"     # 원문 단위(공시는 절, IR은 쪽)마다 본문 하나
_INERT_EF_TYPES = {"legacy", "unknown"}


class DocumentStore:
    def __init__(self, settings: Settings) -> None:
        self._url = settings.chroma_url
        self._path = settings.chroma_local_path
        self._collections: dict[str, Any] = {}
        self._versions: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def search(
        self,
        query_embedding: list[float],
        keys: dict[str, str],
        embed: str,
        as_of: date,
        top_k: int,
        corp_code: str | None = None,
        period: str | None = None,
    ) -> dict[str, Any]:
        """keys: 문서 버전 번호 → 문서 내용 버전. 결과는 {hits, missing_documents}."""
        found = self.search_many([query_embedding], keys, embed, as_of, top_k, corp_code, period)
        return {"hits": found["results"][0], "missing_documents": found["missing_documents"]}

    def search_many(
        self,
        query_embeddings: list[list[float]],
        keys: dict[str, str],
        embed: str,
        as_of: date,
        top_k: int,
        corp_code: str | None = None,
        period: str | None = None,
    ) -> dict[str, Any]:
        """같은 범위의 질의 여러 개를 한 번에 찾는다. 결과는 {results: 질의마다 hits, missing_documents}."""
        empty = [[] for _ in query_embeddings]
        if not keys:
            return {"results": empty, "missing_documents": []}
        collection = self._open()
        stored = self._stored_versions(collection, set(keys.values()))
        mismatched = [
            {"document_version_id": i, "doc_version": v, "embed": stored[v].get("embed", "")}
            for i, v in keys.items() if v in stored and stored[v].get("embed", "") != embed
        ]
        if mismatched:
            raise EmbedMismatch(
                "허용 문서의 임베딩 모델이 요청과 다릅니다.", embed=embed, documents=mismatched
            )
        missing = [
            {"document_version_id": i, "doc_version": v}
            for i, v in keys.items() if v not in stored
        ]
        present = sorted({v for v in keys.values() if v in stored})
        if period:
            present = _of_period(present, stored, period, as_of, corp_code)
        if not present:
            return {"results": empty, "missing_documents": missing}

        where = [
            {"doc_version": {"$in": present}},
            {"published_date": {"$lte": _day(as_of)}},
            {"parse_error": ""},
        ]
        if corp_code:
            where.append({"corp_code": corp_code_of(corp_code) or corp_code})
        try:
            got = collection.query(
                query_embeddings=query_embeddings,
                n_results=top_k,
                where={"$and": where},
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            if "dimension" in str(e).lower():
                raise InvalidQuery("질의 벡터의 차원이 적재본과 다릅니다. 판의 모델로 만드세요.") from e
            raise DocumentsUnavailable("문서 검색 저장소를 읽지 못했습니다.") from e
        ids = {v: i for i, v in keys.items()}
        results = [
            [_hit(ids[meta["doc_version"]], text, meta, 1 - dist) for text, meta, dist in zip(texts, metas, dists)]
            for texts, metas, dists in zip(got["documents"], got["metadatas"], got["distances"])
        ]
        return {"results": results, "missing_documents": missing}

    def _stored_versions(self, collection, versions: set[str]) -> dict[str, dict[str, Any]]:
        """문서 내용 버전마다 저장된 조각 하나의 메타데이터. 조각이 없는 버전은 빠진다. 버전은 불변이라 찾은 값은 기억한다."""
        for v in versions - self._versions.keys():
            try:
                got = collection.get(where={"doc_version": v}, limit=1, include=["metadatas"])
            except Exception as e:
                raise DocumentsUnavailable("문서 검색 저장소를 읽지 못했습니다.") from e
            if got["metadatas"]:
                self._versions[v] = got["metadatas"][0]
        return {v: self._versions[v] for v in versions if v in self._versions}

    def units(self, doc_version: str) -> list[dict[str, Any]]:
        """문서 내용 버전의 원문 단위 목록(본문 없음). 문서에 나오는 순서다. 저장된 것이 없으면 빈 목록."""
        got = self._get_units(where={"doc_version": doc_version}, include=["metadatas"])
        return sorted((_unit(m) for m in got["metadatas"]), key=lambda u: int(u["unitId"][1:]))

    def unit(self, doc_version: str, unit_id: str) -> dict[str, Any]:
        """원문 단위 하나의 본문과 그 안의 표 번호. unit_id는 문서 키를 뺀 's12'(절)·'p3'(쪽)이다."""
        key = doc_version.rpartition("@")[0]
        got = self._get_units(ids=[f"{doc_version}|{key}#{unit_id}"], include=["documents", "metadatas"])
        if not got["ids"]:
            raise UnitNotFound("원문을 찾을 수 없습니다.", unitId=unit_id)
        meta = got["metadatas"][0]
        return {**_unit(meta), "text": got["documents"][0],
                "tableIds": [t for t in (meta.get("table_ids") or "").split(",") if t]}

    def _get_units(self, **query: Any) -> dict[str, Any]:
        collection = self._open(UNITS)
        try:
            return collection.get(**query)
        except Exception as e:
            raise DocumentsUnavailable("문서 원문 저장소를 읽지 못했습니다.") from e

    def _open(self, name: str = COLLECTION):
        with self._lock:
            if name not in self._collections:
                try:
                    collection = self._client().get_collection(name)
                    _reject_stored_embedding_function(collection)
                    self._collections[name] = collection
                except DocumentsUnavailable:
                    raise
                except Exception as e:
                    raise DocumentsUnavailable("문서 검색 저장소를 열지 못했습니다.") from e
            return self._collections[name]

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


def _reject_stored_embedding_function(collection) -> None:
    """chromadb 클라이언트는 컬렉션에 저장된 임베딩 함수를 만들 수 있다. 우리는 쓰지 않으니 있으면 열지 않는다."""
    stored = _stored_embedding_functions([collection.configuration_json, collection.get_model().serialized_schema])
    if stored:
        raise DocumentsUnavailable(f"문서 검색 저장소에 임베딩 함수 설정이 있어 열지 않습니다: {stored}")


def _stored_embedding_functions(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "embedding_function" and isinstance(value, dict) and (
                    value.get("type") not in _INERT_EF_TYPES or value.get("name")):
                found.append(str(value.get("name") or value.get("type")))
            found += _stored_embedding_functions(value)
    elif isinstance(node, list):
        for value in node:
            found += _stored_embedding_functions(value)
    return found


def _day(d: date) -> int:
    return int(d.strftime("%Y%m%d"))


def _of_period(
    versions: list[str], stored: dict[str, dict[str, Any]], period: str, as_of: date, corp_code: str | None
) -> list[str]:
    """period('2025Q3', '2025', 'Q3')에 맞는 가장 최근 분기의 문서 버전. 검색 범위 안에 없으면 빈 목록."""
    year, _, quarter = period.partition("Q")
    corp = corp_code_of(corp_code) or corp_code if corp_code else None
    found: dict[str, list[str]] = {}
    for v in versions:
        m = stored[v]
        p = m.get("period") or ""
        if (corp and m.get("corp_code") != corp) or m.get("published_date", 0) > _day(as_of):
            continue
        if p[:4].startswith(year) and (not quarter or p.endswith("Q" + quarter)):
            found.setdefault(p, []).append(v)
    return found[max(found)] if found else []


def _unit(m: dict[str, Any]) -> dict[str, Any]:
    return {"unitId": m["unit_id"].rpartition("#")[2], "title": m.get("unit_title") or "", "page": m.get("page") or None}


def _hit(doc_id: str, text: str, m: dict[str, Any], score: float) -> dict[str, Any]:
    d = str(m["published_date"])
    return {
        "document_version_id": doc_id,
        "doc_version": m["doc_version"],
        "document_key": m.get("document_key"),
        "company": m.get("company"),
        "doc_type": m.get("doc_type"),
        "period": m.get("period"),
        "published_date": f"{d[:4]}-{d[4:6]}-{d[6:]}",
        "unit_id": m.get("unit_id") or None,
        "page": m.get("page") or None,
        "section": m.get("section") or None,
        "table_ids": [t for t in (m.get("table_ids") or "").split(",") if t],
        "text": text,
        "score": round(score, 4),
        "cite": f"[doc:{doc_id}]",
    }
