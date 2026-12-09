"""Kafka 메시지 공통 봉투(docs/backend/kafka.md 3장). backend-common `EventEnvelope`·`EventJson`과 같은 모양이다.

    { eventId, eventType, eventVersion, occurredAt, traceId, payload }

모르는 필드는 무시한다. 시각은 UTC ISO-8601 문자열(`Z`)이다.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

# 레코드 헤더의 추적 ID 이름(kafka.md 3장). 봉투의 traceId와 같은 값을 싣는다
TRACE_HEADER = "traceId"


class InvalidEnvelopeError(ValueError):
    """봉투 규약에 맞지 않는 메시지. 다시 받아도 같으므로 다시 시도하지 않는다."""


@dataclass(frozen=True)
class Envelope:
    event_id: str
    event_type: str
    event_version: int
    occurred_at: str
    trace_id: str | None
    payload: dict[str, Any]


def utc_now() -> str:
    """지금 시각을 봉투·상태 이벤트 형식(UTC, 초 단위 밑 6자리, `Z`)으로."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def read(value: bytes | str | None) -> Envelope:
    """메시지 값을 봉투로 읽는다.

    Raises:
        InvalidEnvelopeError: JSON이 아니거나, 필수 필드가 없거나 타입이 다를 때
    """
    if value is None:
        raise InvalidEnvelopeError("값이 없음")
    try:
        data = json.loads(value)
    except (ValueError, UnicodeDecodeError) as e:
        raise InvalidEnvelopeError("JSON이 아님") from e
    except RecursionError as e:
        # 아주 깊게 중첩된 값. 잡지 않으면 소비 스레드가 멈춰 그 작업 종류를 더 받지 못한다
        raise InvalidEnvelopeError("JSON 중첩이 너무 깊음") from e
    if not isinstance(data, dict):
        raise InvalidEnvelopeError("객체가 아님")
    event_id, event_type, version = data.get("eventId"), data.get("eventType"), data.get("eventVersion")
    occurred_at, trace_id, payload = data.get("occurredAt"), data.get("traceId"), data.get("payload")
    # bool은 int의 하위 타입이라 True가 1로 통과하지 않게 type으로 비교한다
    if not isinstance(event_id, str) or not isinstance(event_type, str) or type(version) is not int:
        raise InvalidEnvelopeError("eventId·eventType·eventVersion 형식이 다름")
    if not isinstance(occurred_at, str) or not isinstance(payload, dict):
        raise InvalidEnvelopeError("occurredAt·payload 형식이 다름")
    if trace_id is not None and not isinstance(trace_id, str):
        raise InvalidEnvelopeError("traceId 형식이 다름")
    return Envelope(event_id, event_type, version, occurred_at, trace_id, payload)


def write(event_type: str, event_version: int, payload: dict[str, Any], trace_id: str | None = None) -> bytes:
    """봉투 JSON을 만든다. 추적 ID가 없으면 새로 만든다(요청 밖에서 생긴 이벤트, kafka.md 3장)."""
    envelope = {
        "eventId": str(uuid.uuid4()),
        "eventType": event_type,
        "eventVersion": event_version,
        "occurredAt": utc_now(),
        "traceId": trace_id or str(uuid.uuid4()),
        "payload": payload,
    }
    return json.dumps(envelope, ensure_ascii=False).encode("utf-8")


def trace_id_of(value: bytes) -> str:
    """write()가 만든 봉투에서 추적 ID를 꺼낸다(레코드 헤더에 같은 값을 싣기 위해)."""
    return json.loads(value)["traceId"]
