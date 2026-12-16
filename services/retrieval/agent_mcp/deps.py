"""도구에 주입하는 값. 범위는 LLM이 정하면 안 되므로 도구 인자가 아니라 X-Scope-* 헤더에서만 읽는다.

| 헤더 | |
|---|---|
| X-Scope-Job-Id | 필수 |
| X-Scope-As-Of-Date | 필수, yyyy-MM-dd |
| X-Scope-Data-Version-Id, X-Scope-Duckdb-Path | 함께 주거나 둘 다 뺀다 |
| X-Scope-Allowed-Document-Ids | 쉼표로. 빈 값은 허용 문서 0개 |
| X-Scope-Allowed-Document-Keys | 공용 문서의 `번호=문서 내용 버전`을 쉼표로. 번호는 허용 목록 안에 있어야 한다 |
| X-Scope-Embed | 판의 임베딩 모델 `모델@커밋`. 문서 검색에 필수 |
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date

from fastmcp.dependencies import CurrentHeaders, CurrentRequest, Depends
from pydantic import ValidationError
from starlette.requests import Request

from errors import InvalidScope
from stores.chroma.documents import DocumentStore
from stores.duckdb.version import DataVersion, OpenVersion
from stores.embedder import QueryEmbedder
from stores.files.prepared import PreparedStore
from stores.ingest import IngestClient

logger = logging.getLogger(__name__)

_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")
_DOC_VERSION = re.compile(r"[A-Za-z0-9._:-]{1,200}@[A-Za-z0-9]{1,64}")
_EMBED = re.compile(r"[A-Za-z0-9._/:-]{1,200}@[A-Za-z0-9]{1,64}")


@dataclass(frozen=True)
class Scope:
    job_id: str
    as_of: date
    data_version: DataVersion | None
    allowed_document_ids: tuple[str, ...] | None
    allowed_document_keys: dict[str, str]
    embed: str | None


def parse_scope(headers: dict[str, str]) -> Scope:
    h = {k.lower(): v.strip() for k, v in headers.items()}
    job_id = h.get("x-scope-job-id", "")
    if not _ID.fullmatch(job_id):
        raise InvalidScope("X-Scope-Job-Id가 없거나 형식이 틀렸습니다.")
    try:
        as_of = date.fromisoformat(h.get("x-scope-as-of-date", ""))
    except ValueError:
        raise InvalidScope(
            "X-Scope-As-Of-Date가 없거나 yyyy-MM-dd가 아닙니다."
        ) from None

    version_id, path = h.get("x-scope-data-version-id", ""), h.get(
        "x-scope-duckdb-path", ""
    )
    if bool(version_id) != bool(path):
        raise InvalidScope(
            "X-Scope-Data-Version-Id와 X-Scope-Duckdb-Path는 함께 보내야 합니다."
        )
    try:
        version = (
            DataVersion(id=int(version_id), duckdb_path=path) if version_id else None
        )
    except (ValueError, ValidationError):
        raise InvalidScope("데이터 판 헤더 형식이 틀렸습니다.") from None

    allowed = None
    if "x-scope-allowed-document-ids" in h:
        allowed = tuple(
            dict.fromkeys(
                x.strip()
                for x in h["x-scope-allowed-document-ids"].split(",")
                if x.strip()
            )
        )
        if not all(_ID.fullmatch(x) for x in allowed):
            raise InvalidScope("X-Scope-Allowed-Document-Ids 형식이 틀렸습니다.")
    keys = _document_keys(h.get("x-scope-allowed-document-keys", ""), allowed)

    embed = h.get("x-scope-embed") or None
    if embed and not _EMBED.fullmatch(embed):
        raise InvalidScope("X-Scope-Embed 형식이 틀렸습니다. '모델@커밋'이어야 합니다.")
    return Scope(job_id, as_of, version, allowed, keys, embed)


def _document_keys(raw: str, allowed: tuple[str, ...] | None) -> dict[str, str]:
    keys: dict[str, str] = {}
    for item in (x.strip() for x in raw.split(",") if x.strip()):
        doc_id, _, doc_version = item.partition("=")
        if not _ID.fullmatch(doc_id) or not _DOC_VERSION.fullmatch(doc_version):
            raise InvalidScope("X-Scope-Allowed-Document-Keys 형식이 틀렸습니다. '번호=문서키@지문'이어야 합니다.")
        if allowed is None or doc_id not in allowed:
            raise InvalidScope("X-Scope-Allowed-Document-Keys의 번호가 허용 문서 목록에 없습니다.", document_version_id=doc_id)
        if keys.get(doc_id, doc_version) != doc_version:
            raise InvalidScope("같은 번호에 문서 내용 버전이 둘입니다.", document_version_id=doc_id)
        keys[doc_id] = doc_version
    return keys


def current_scope(headers: dict[str, str] = CurrentHeaders()) -> Scope:
    scope = parse_scope(headers)
    logger.info("MCP job=%s as_of=%s", scope.job_id, scope.as_of)
    return scope


@asynccontextmanager
async def leased_version(
    scope: Scope = Depends(current_scope), request: Request = CurrentRequest()
) -> AsyncIterator[OpenVersion]:
    """판 빌리기(처음 보는 판은 S3 받기·DuckDB 열기)와 반납을 워커 스레드에서 한다.
    의존성은 이벤트 루프에서 풀리므로, 그대로 두면 받는 동안 화면 요청과 /health까지 멈춘다.
    빌리는 중에 요청이 취소되면, 빌리기가 끝난 뒤 반납한다."""
    if scope.data_version is None:
        raise InvalidScope("이 작업에는 데이터 판이 없습니다.")
    lease = request.state.versions.lease(scope.data_version)
    enter = asyncio.ensure_future(asyncio.to_thread(lease.__enter__))
    try:
        opened = await asyncio.shield(enter)
    except asyncio.CancelledError:
        enter.add_done_callback(lambda t: _release_after(t, lease))
        raise
    try:
        yield opened
    finally:
        await asyncio.shield(asyncio.to_thread(lease.__exit__, None, None, None))


@asynccontextmanager
async def optional_version(
    scope: Scope = Depends(current_scope), request: Request = CurrentRequest()
) -> AsyncIterator[OpenVersion | None]:
    """판 헤더가 있을 때만 판을 빌린다. 없으면 None을 준다(판 없이도 되는 도구용)."""
    if scope.data_version is None:
        yield None
        return
    async with leased_version(scope, request) as opened:
        yield opened


def _release_after(entered: asyncio.Future, lease) -> None:
    if not entered.cancelled() and entered.exception() is None:
        asyncio.get_running_loop().run_in_executor(None, lease.__exit__, None, None, None)


def allowed_documents(scope: Scope = Depends(current_scope)) -> tuple[str, ...]:
    if scope.allowed_document_ids is None:
        raise InvalidScope("이 작업에는 허용 문서 목록(X-Scope-Allowed-Document-Ids)이 없습니다.")
    return scope.allowed_document_ids


def allowed_document_keys(scope: Scope = Depends(current_scope)) -> dict[str, str]:
    allowed_documents(scope)
    return scope.allowed_document_keys


def current_embed(scope: Scope = Depends(current_scope)) -> str:
    if scope.embed is None:
        raise InvalidScope("이 작업에는 임베딩 모델(X-Scope-Embed)이 없습니다.")
    return scope.embed


def query_embedder(request: Request = CurrentRequest()) -> QueryEmbedder:
    return request.state.embedder


def document_store(request: Request = CurrentRequest()) -> DocumentStore:
    return request.state.documents


def prepared_store(request: Request = CurrentRequest()) -> PreparedStore:
    return request.state.prepared


def ingest_client(request: Request = CurrentRequest()) -> IngestClient:
    return request.state.ingest
