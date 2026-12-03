"""올린 자료의 준비 결과 읽기. job-shell이 파일 저장소 prepared/{documentVersionId}.json에 남긴 JSON을 읽기만 한다.
허용 목록 확인은 부르는 쪽이 먼저 한다. 파일이 있다는 이유만으로 읽기를 허용하지 않는다."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic.alias_generators import to_camel

from config import Settings
from errors import UploadInvalid, UploadNotReady, UploadStoreUnavailable

PREFIX = "prepared/"


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="ignore")


class Figure(_Camel):
    label: str
    value: float
    unit: str
    period: str


class Prepared(_Camel):
    schema_version: Literal[1]
    document_version_id: str
    published_date: date
    summary: str | None
    figures: list[Figure]
    tags: list[str]


class PreparedStore:
    def __init__(self, settings: Settings, s3_client_factory: Callable[[], Any] | None = None) -> None:
        self._settings = settings
        self._s3_client_factory = s3_client_factory or self._default_s3_client

    def read(self, document_version_id: str) -> Prepared:
        key = f"{PREFIX}{document_version_id}.json"
        raw = self._read_local(key) if self._settings.file_storage_dir else self._read_s3(key)
        try:
            prepared = Prepared.model_validate(json.loads(raw))
        except (ValueError, ValidationError) as e:
            raise UploadInvalid("준비 결과 파일이 계약과 맞지 않습니다.", document_version_id=document_version_id) from e
        if prepared.document_version_id != document_version_id:
            raise UploadInvalid("준비 결과 파일의 문서 버전 번호가 다릅니다.", document_version_id=document_version_id)
        return prepared

    def _read_local(self, key: str) -> bytes:
        path = Path(self._settings.file_storage_dir) / key
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise _not_ready() from None
        except OSError as e:
            raise UploadStoreUnavailable("파일 저장소를 읽지 못했습니다.") from e

    def _read_s3(self, key: str) -> bytes:
        bucket = self._settings.file_storage_s3_bucket
        if not bucket:
            raise UploadStoreUnavailable("파일 저장소(FILE_STORAGE_S3_BUCKET)가 설정되지 않았습니다.")
        try:
            return self._s3_client_factory().get_object(Bucket=bucket, Key=key)["Body"].read()
        except Exception as e:
            if _s3_code(e) in {"NoSuchKey", "404"}:
                raise _not_ready() from None
            raise UploadStoreUnavailable("파일 저장소를 읽지 못했습니다.") from e

    def _default_s3_client(self) -> Any:
        import boto3

        return boto3.client("s3", region_name=self._settings.aws_region)


def _not_ready() -> UploadNotReady:
    return UploadNotReady("올린 자료의 준비 결과가 아직 없습니다.")


def _s3_code(e: Exception) -> str | None:
    return (getattr(e, "response", None) or {}).get("Error", {}).get("Code")
