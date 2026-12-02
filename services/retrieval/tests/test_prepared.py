import io

import pytest

from config import Settings
from errors import UploadInvalid, UploadNotReady, UploadStoreUnavailable
from stores.files.prepared import PreparedStore


@pytest.fixture
def store(file_storage_dir) -> PreparedStore:
    return PreparedStore(Settings(internal_api_key="k", file_storage_dir=str(file_storage_dir)))


def test_reads_contract(store) -> None:
    p = store.read("51")
    assert (p.document_version_id, p.published_date.isoformat(), p.summary) == ("51", "2026-03-02", "2026년 예산서")
    assert p.figures[0].label == "설비투자" and p.figures[0].value == 1.2e12 and p.tags == ["capex"]


def test_missing_file_is_not_ready(store) -> None:
    with pytest.raises(UploadNotReady):
        store.read("60")


@pytest.mark.parametrize("doc", ["53", "54", "55"])   # 모르는 버전, 다른 문서 번호, 깨진 JSON
def test_contract_errors(store, doc) -> None:
    with pytest.raises(UploadInvalid):
        store.read(doc)


class FakeS3:
    def __init__(self, objects, fail=None):
        self.objects, self.fail, self.calls = objects, fail, []

    def get_object(self, Bucket, Key):
        self.calls.append((Bucket, Key))
        if self.fail:
            raise self.fail
        if Key not in self.objects:
            raise _client_error("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Key])}


def _client_error(code):
    e = Exception(code)
    e.response = {"Error": {"Code": code}}
    return e


def _s3_store(fake) -> PreparedStore:
    settings = Settings(internal_api_key="k", file_storage_s3_bucket="files", aws_region="ap-northeast-2")
    return PreparedStore(settings, s3_client_factory=lambda: fake)


def test_s3_reads_prepared_key(file_storage_dir) -> None:
    fake = FakeS3({"prepared/51.json": (file_storage_dir / "prepared" / "51.json").read_bytes()})
    assert _s3_store(fake).read("51").document_version_id == "51"
    assert fake.calls == [("files", "prepared/51.json")]


def test_s3_missing_is_not_ready() -> None:
    with pytest.raises(UploadNotReady):
        _s3_store(FakeS3({})).read("51")


def test_s3_access_error_is_unavailable() -> None:
    with pytest.raises(UploadStoreUnavailable):
        _s3_store(FakeS3({}, fail=_client_error("AccessDenied"))).read("51")


def test_not_configured_is_unavailable() -> None:
    with pytest.raises(UploadStoreUnavailable):
        PreparedStore(Settings(internal_api_key="k")).read("51")
