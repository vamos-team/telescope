"""조회 오류. 응답은 { code, message, ...extra } 한 모양이다(main의 처리기가 바꾼다).
부르는 쪽(research·agent)은 HTTP 상태보다 code로 갈래를 나눈다."""
from __future__ import annotations

from typing import Any


class RetrievalError(Exception):
    status_code = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.message = message
        self.extra = extra

    def body(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, **self.extra}


class InvalidDataVersion(RetrievalError):
    """dataVersion 모양이 틀렸거나 허용 위치 밖이다. 다른 판으로 대신 열지 않는다."""
    status_code = 422
    code = "INVALID_DATA_VERSION"


class DataVersionNotFound(RetrievalError):
    """알려 준 판의 파일이 저장소에 없다."""
    status_code = 422
    code = "DATA_VERSION_NOT_FOUND"


class TableNotFound(RetrievalError):
    status_code = 404
    code = "TABLE_NOT_FOUND"


class UnitNotFound(RetrievalError):
    """문서에 그 원문 단위(절·쪽)가 없다."""
    status_code = 404
    code = "UNIT_NOT_FOUND"


class TableGone(RetrievalError):
    """정정공시로 이 tableId의 공시가 적재본에서 빠졌다. supersededBy로 새 표를 알려 준다."""
    status_code = 410
    code = "TABLE_GONE"


class InvalidQuery(RetrievalError):
    status_code = 422
    code = "INVALID_QUERY"


class InvalidScope(RetrievalError):
    """X-Scope-* 헤더가 없거나 틀렸다."""
    status_code = 422
    code = "INVALID_SCOPE"


class Busy(RetrievalError):
    """조회가 밀려 정해진 시간 안에 시작하지 못했다. 잠시 뒤 다시 부르면 된다."""
    status_code = 503
    code = "BUSY"


class DocumentsUnavailable(RetrievalError):
    """문서 검색 저장소(Chroma)가 설정되지 않았거나 열리지 않는다."""
    status_code = 503
    code = "DOCUMENTS_UNAVAILABLE"


class DocumentNotAllowed(RetrievalError):
    """허용 문서 목록에 없는 문서를 읽으려 했다."""
    status_code = 403
    code = "DOCUMENT_NOT_ALLOWED"


class UploadNotReady(RetrievalError):
    """올린 자료의 준비 결과를 읽을 경로가 아직 없다(#134)."""
    status_code = 503
    code = "UPLOAD_NOT_READY"


class UploadStoreUnavailable(RetrievalError):
    """파일 저장소가 설정되지 않았거나 읽지 못했다(권한·연결)."""
    status_code = 503
    code = "UPLOAD_STORE_UNAVAILABLE"


class UploadInvalid(RetrievalError):
    """준비 결과 파일이 JSON 계약(schemaVersion 1)과 맞지 않는다."""
    status_code = 502
    code = "UPLOAD_INVALID"


class EmbedMismatch(RetrievalError):
    """허용 문서 버전의 임베딩 모델이 요청의 X-Scope-Embed와 다르다. documents에 해당 문서가 붙는다."""
    status_code = 422
    code = "EMBED_MISMATCH"


class NewsNotFound(RetrievalError):
    """없는 기사이거나 기준 시점 뒤에 발행된 기사다(별칭으로도 찾지 못함)."""
    status_code = 404
    code = "NEWS_NOT_FOUND"


class NewsUnavailable(RetrievalError):
    """판에 news 스키마가 없다(#322 적재 전 판). 다른 판으로 대신 찾지 않는다."""
    status_code = 422
    code = "NEWS_UNAVAILABLE"


class NewsLiveUnavailable(RetrievalError):
    """네이버 뉴스 실시간 검색을 할 수 없다(ingestion-worker 주소 없음·연결 실패·네이버 키 없음·네이버 호출 실패).
    판의 뉴스(search_news)는 그대로 쓸 수 있다. `status`에 ingestion-worker가 준 HTTP 상태가 붙을 수 있다."""
    status_code = 503
    code = "NEWS_LIVE_UNAVAILABLE"


class EmbedUnavailable(RetrievalError):
    status_code = 503
    code = "EMBED_UNAVAILABLE"
