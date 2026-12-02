"""도구에 주입하는 값. 범위는 LLM이 정하면 안 되므로 도구 인자가 아니라 X-Scope-* 헤더에서만 읽는다.

| 헤더 | |
|---|---|
| X-Scope-Job-Id | 필수 |
| X-Scope-As-Of-Date | 필수, yyyy-MM-dd |
| X-Scope-Data-Version-Id, X-Scope-Duckdb-Path | 함께 주거나 둘 다 뺀다 |
| X-Scope-Allowed-Document-Ids | 쉼표로. 빈 값은 허용 문서 0개 |
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from fastmcp.dependencies import CurrentHeaders, CurrentRequest, Depends
from pydantic import ValidationError
from starlette.requests import Request

from errors import InvalidScope
from stores.chroma.documents import DocumentStore
from stores.duckdb.version import DataVersion, OpenVersion
from stores.files.prepared import PreparedStore

logger = logging.getLogger(__name__)

_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")


@dataclass(frozen=True)
class Scope:
    job_id: str
    as_of: date
    data_version: DataVersion | None
    allowed_document_ids: tuple[str, ...] | None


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
    return Scope(job_id, as_of, version, allowed)


def current_scope(headers: dict[str, str] = CurrentHeaders()) -> Scope:
    scope = parse_scope(headers)
    logger.info("MCP job=%s as_of=%s", scope.job_id, scope.as_of)
    return scope


@contextmanager
def leased_version(
    scope: Scope = Depends(current_scope), request: Request = CurrentRequest()
) -> Iterator[OpenVersion]:
    if scope.data_version is None:
        raise InvalidScope("이 작업에는 데이터 판이 없습니다.")
    with request.state.versions.lease(scope.data_version) as opened:
        yield opened


def allowed_documents(scope: Scope = Depends(current_scope)) -> tuple[str, ...]:
    if scope.allowed_document_ids is None:
        raise InvalidScope("이 작업에는 허용 문서 목록(X-Scope-Allowed-Document-Ids)이 없습니다.")
    return scope.allowed_document_ids


def document_store(request: Request = CurrentRequest()) -> DocumentStore:
    return request.state.documents


def prepared_store(request: Request = CurrentRequest()) -> PreparedStore:
    return request.state.prepared
