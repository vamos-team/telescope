"""공용 자료 적재 작업(#135, #281). 통합 수집·적재 함수를 호출하고 새 DuckDB 판과 문서 단계 경고를 돌려준다.

배치를 돌리는 일(언제·무엇을·결과 기록)은 backend 담당이고, 수집기(`collectors.sync`)·
적재기(`loaders.sync`) 코드는 ai 담당이다. 이 모듈은 그 둘을 순서대로 부르는 연결만 한다.

- 판마다 다른 파일을 만든다: `<data_dir>/duckdb/finance-<dataSyncRunId>.duckdb`. 기존 판 파일은 건드리지 않는다
  (적재기가 `.tmp`로 만들고 검증한 뒤 이름을 바꾼다). 지금 쓸 판은 backend가 정한다(`DataVersion`).
  판 폴더(`duckdb_dir`)를 따로 주면 그 폴더에 만든다(#446). 판은 무작위 쓰기가 많아 EFS 같은 네트워크 저장소에서는
  크게 느려지므로, 운영은 노드 로컬 디스크에서 만들고 S3로 올린다. 원본·문서 위치는 바뀌지 않는다.
- 원본은 `<data_dir>/raw/`에 쌓는다. 이미 받은 파일은 수집기가 다시 받지 않는다.
- 한 프로세스에서 적재는 한 번에 하나만 돈다(잠금). 실행끼리 같은 원본 폴더와 같은 임시 파일 이름(`.part`)을 쓰므로
  둘이 겹치면 한쪽이 파일을 못 찾아 실패한다. backend가 한 번에 한 건만 시작하지만, 시작 응답을 못 받은 사이 다음
  실행이 생기는 경우까지 막는다. ai/server는 한 프로세스로 돈다(작업 실행은 스레드). 여러 프로세스가 같은 폴더를
  쓰게 되면 파일 잠금으로 바꿔야 한다.
- 수집기·적재기는 무거운 의존성(duckdb, lxml, 임베딩 모델)을 쓰므로 실행할 때 불러온다.
- 운영(S3_BUCKET 설정)에서는 새 판을 S3 `duckdb/finance-<실행번호>.duckdb`에 올리고 그 키를 판 위치로 돌려준다(#215).
  다 올라간 뒤에만 성공이다. 올린 뒤 파드 안 판 파일은 지운다(S3가 원본, 작업 볼륨이 차지 않게). 원본(raw/)은 남긴다.
  실패하거나 멈춘 실행이 남긴 판 파일은 하루가 지난 뒤 다음 적재가 시작할 때 지운다(#339).
  같은 실행 번호로 다시 돌면 같은 키에 다시 올린다.
"""

import inspect
import logging
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn

logger = logging.getLogger(__name__)

# 사용자(관리자)에게 보이는 문구. 내부 경로·API 키·예외 원문을 넣지 않는다
API_KEY_MISSING_MESSAGE = "DART API 키가 설정되지 않았습니다."
COLLECT_FAILED_MESSAGE = "DART에서 공시를 받지 못했습니다."
LOAD_FAILED_MESSAGE = "재무 데이터를 적재하지 못했습니다."
NOTHING_TO_LOAD_MESSAGE = "적재할 공시가 없습니다."
UPLOAD_FAILED_MESSAGE = "재무 데이터 판을 저장하지 못했습니다."
LOCK_BUSY_MESSAGE = "이전 적재가 아직 끝나지 않아 시작하지 못했습니다. 멈춘 적재라면 ingestion-worker를 다시 배포해 주세요."
# 앞 적재의 잠금을 기다리는 최대 시간(#874). 정상이면 research가 앞 적재가 끝난 뒤에만 다음 적재를 만들므로 잠금은 비어 있다.
# 잡혀 있으면 앞 적재가 실행 상한을 넘겨 멈춘 것이라, 오래 기다리지 않고 실패해 실행 자리를 놓는다.
LOCK_WAIT_SECONDS = 60.0

# 실패하거나 멈춘 실행이 남긴 판 파일·임시 파일과, 건너뛰기에서 받다 남은 지난 판(`base-<판 번호>`, #487).
# 실행·판 번호가 아닌 이름(사람이 둔 파일)은 맞지 않는다
LEFTOVER_PATTERN = re.compile(r"(?:finance|base)-\d+\.duckdb(\..+)?")
# 이보다 최근에 바뀐 파일은 다른 프로세스가 쓰는 중일 수 있어 지우지 않는다
LEFTOVER_AGE_SECONDS = 24 * 60 * 60

# S3에 올리는 판의 위치. 키는 `duckdb/finance-<실행번호>.duckdb`(retrieval이 이 키로 판을 연다)
DUCKDB_KEY_PREFIX = "duckdb/"

Collector = Callable[[str, str, str, Path], dict]
Loader = Callable[..., dict]
# 로컬 판 파일을 저장소 키로 올린다. 실패하면 예외를 던진다
Uploader = Callable[[Path, str], None]
# 저장소 키의 판을 로컬 파일로 받는다(#487, 건너뛰기에서 지난 판을 쓸 때). 실패하면 예외를 던진다
Downloader = Callable[[str, Path], None]

# 적재기가 단계별로 돌려주는 처리 결과(#487)
STAGE_RESULTS = frozenset({"skipped", "rebuilt"})


def _default_collect(corp_code: str, start: str, end: str, raw_dir: Path,
                     company: dict[str, Any] | None = None) -> dict:
    """ai 담당 통합 수집기를 부른다(XBRL·공시 원문·잠정실적·IR).

    `company`(#902, 이름·종목코드·뉴스 검색어)는 수집기가 그 인자를 받을 때만 넘긴다. 받기 전의 수집기는 지금처럼
    고유번호와 자기 설정으로 수집한다."""
    from collectors.sync import collect

    if company is not None and _accepts_keyword(collect, "company"):
        return collect(corp_code, start, end, raw_dir, company=company)
    return collect(corp_code, start, end, raw_dir)


def _default_load(out: Path, zips: list[Path], corp_codes: list[str],
                  previous: dict[str, Any] | None = None,
                  companies: list[dict[str, Any]] | None = None) -> dict:
    """ai 담당 통합 적재기를 부른다(DuckDB 판·ChromaDB 문서).

    `previous`(#487)와 `companies`(#902, 판에 남길 회사 목록)는 적재기가 그 인자를 받을 때만 넘긴다. 받기 전의 적재기는
    지금처럼 동작한다."""
    from loaders.sync import load

    return load(out, zips, corp_codes, **_load_kwargs(load, previous, companies))


def _accepts_keyword(fn: Callable[..., Any], name: str) -> bool:
    """함수가 `name` 키워드 인자를 받는지. ai 함수에 새 인자를 붙이기 전후를 함께 지원하려고 쓴다(#487·#902)."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _accepts_previous(fn: Callable[..., Any]) -> bool:
    """적재기가 `previous` 키워드 인자를 받는지. 받지 않으면 지난 판 정보를 넘기지 않는다(전체를 다시 만듦)."""
    return _accepts_keyword(fn, "previous")


def _load_kwargs(load: Callable[..., Any], previous: dict[str, Any] | None,
                 companies: list[dict[str, Any]] | None) -> dict[str, Any]:
    """적재기에 넘길 선택 인자. 값이 있고 적재기가 받는 것만 담는다."""
    kwargs: dict[str, Any] = {}
    if previous is not None and _accepts_keyword(load, "previous"):
        kwargs["previous"] = previous
    if companies and _accepts_keyword(load, "companies"):
        kwargs["companies"] = companies
    return kwargs


def _stage_fingerprints(stats: dict, job_id: str) -> dict[str, str] | None:
    """적재기가 돌려준 단계별 입력 지문(#487). 모양이 틀리면 버린다(다음 적재가 전체를 다시 만들어 안전하다)."""
    raw = stats.get("stageFingerprints")
    if raw is None:
        return None
    if (not isinstance(raw, dict) or not raw
            or any(not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
                   for k, v in raw.items())):
        logger.warning("적재기 단계별 지문이 계약과 달라 버림: job_id=%s", job_id)
        return None
    return dict(raw)


def _stages(stats: dict, job_id: str) -> dict[str, str] | None:
    """적재기가 돌려준 단계별 처리(`skipped`·`rebuilt`, #487). 계약과 다른 항목만 버리고 나머지는 남긴다.

    research는 `documents: skipped`로 문서 승계를 정하므로, 다른 단계 값이 틀렸다고 이 표시까지 버리지 않는다.
    남는 항목이 없으면 `None`.
    """
    raw = stats.get("stages")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        logger.warning("적재기 단계별 처리 결과가 계약과 달라 버림: job_id=%s", job_id)
        return None
    # 값이 목록·객체처럼 해시할 수 없으면 집합 조회가 예외를 내므로 문자열인지 먼저 본다
    kept = {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str) and v in STAGE_RESULTS}
    if len(kept) != len(raw):
        logger.warning("적재기 단계별 처리 결과 중 계약과 다른 항목을 버림: job_id=%s, 버린 수=%d",
                       job_id, len(raw) - len(kept))
    return kept or None


# 적재기가 단계마다 돌려주는 적재 건수 중 research가 알림에 쓰는 것. 숫자만 골라 넘긴다
LOADED_FIELDS = {"prelim": ("filings", "values", "superseded"), "market": ("companies", "symbols", "price_rows"),
                 "news": ("articles", "with_body"), "disclosures": ("filings", "fields")}


def _loaded(stats: dict) -> dict[str, dict[str, int]]:
    """단계별 적재 건수. 정수가 아닌 값·음수는 버리고, 단계 결과가 없으면(건너뛴 단계) 그 단계도 뺀다. 진단용이라 실패시키지 않는다."""
    out: dict[str, dict[str, int]] = {}
    for step, keys in LOADED_FIELDS.items():
        raw = stats.get(step)
        if not isinstance(raw, dict):
            continue
        kept = {k: raw[k] for k in keys if type(raw.get(k)) is int and raw[k] >= 0}
        if kept:
            out[step] = kept
    return out


# 경고로 보이는 단계. 앞의 넷은 공용 문서, 그다음 둘은 판의 뉴스·시세(#506), 마지막 둘은 판의 수시공시·선(#512)
DOCUMENT_STEPS = ("documents", "dart_documents", "repair", "prelim_documents", "news", "market", "disclosures", "links")
# 적재기가 단계 전체 예외를 잡아 `{"error": 예외 이름}`만 남기고 `failedSteps`에는 넣지 않을 수 있는 단계(#506, #512)
ERROR_ONLY_STEPS = frozenset({"news", "market", "disclosures", "links"})


def _document_warnings(stats: dict) -> dict:
    """경고는 고정 단계명·개수만 전달한다. 문서별 예외 원문이나 파일 경로를 응답에 넣지 않는다."""
    failed = stats.get("failedSteps", [])
    if not isinstance(failed, list) or any(not isinstance(step, str) or step not in DOCUMENT_STEPS for step in failed):
        raise ValueError("invalid failedSteps")
    failed = set(failed)
    # AI 적재기는 개별 문서 오류를 잡고 계속한다. 단계 전체 예외가 없어도 해당 단계를 경고로 표시한다.
    # 뉴스·시세·수시공시·선은 판 적재가 예외로 끝나면 `error`만 남으므로 그것으로 경고를 표시한다(재무 판은 그대로 켠다).
    for step in DOCUMENT_STEPS:
        details = stats.get(step, {})
        if not isinstance(details, dict):
            raise ValueError("invalid document step result")
        if details.get("failed_docs") or (step in ERROR_ONLY_STEPS and "error" in details):
            failed.add(step)
    counts = {}
    for key in ("rawOnly", "parsePending"):
        value = stats.get(key, 0)
        if type(value) is not int or not 0 <= value <= 2**31 - 1:
            raise ValueError("invalid document warning count")
        counts[key] = value
    return {"failedSteps": [step for step in DOCUMENT_STEPS if step in failed], **counts}


# 공용 문서 목록에서 backend로 넘기는 필드(#288·#325). 원본(sourceFile)·문서 JSON(docJson) 위치는 각각 `raw/`·`documents/` 기준 상대 경로이고,
# backend가 실행 이력에 추적용으로만 남긴다
DOCUMENT_FIELDS = ("documentKey", "docVersion", "corpCode", "docType", "title", "publishedDate", "validTo", "sha256",
                   "sourceFile", "docJson", "parseStatus", "ready", "reason", "chunks", "units", "storedChunks",
                   "storedUnits", "summary", "summaryVersion")
PATH_FIELDS = ("sourceFile", "docJson")


def _documents(stats: dict) -> dict:
    """판에 들어간 공용 문서 목록과 임베딩 모델을 넘긴다(#288·#325). backend가 `ready`인 문서만 등록한다.

    이전 적재기 결과처럼 목록이 없으면 빈 목록이다. 목록·항목 모양이 다르거나, 쓸 수 있는 문서가 있는데 임베딩 모델이
    없으면(검색어 벡터를 맞출 수 없음) 계약 위반으로 본다."""
    embed = stats.get("embed")
    if embed is not None and (not isinstance(embed, str) or not embed.strip()):
        raise ValueError("invalid embed")
    # 키가 없거나 null일 때만 빈 목록이다. 빈 문자열·0·{} 같은 다른 값은 목록이 아니라 계약 위반이다
    items = stats.get("documentList")
    if items is None:
        items = []
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("invalid documentList")
    if any(not isinstance(item.get("ready"), bool) for item in items):
        raise ValueError("invalid document ready flag")
    if embed is None and any(item["ready"] for item in items):
        raise ValueError("ready documents without embed")
    return {"embed": embed, "documentList": [_document(item) for item in items]}


def _document(item: dict) -> dict:
    """넘길 필드만 고른다. 위치가 상대 경로가 아니면(파드 안 절대 경로·상위 폴더) 비운다."""
    out = {k: item.get(k) for k in DOCUMENT_FIELDS}
    for key in PATH_FIELDS:
        value = out[key]
        if value is not None and (not isinstance(value, str) or value.startswith("/") or ".." in Path(value).parts):
            out[key] = None
    return out


def make_s3_uploader(client: Any, bucket: str) -> Uploader:
    """판 파일을 S3 버킷에 올리는 함수를 만든다. 자격증명은 boto3 기본 체인(배포는 IRSA)이다.
    `upload_file`은 큰 파일을 나눠 올리고(multipart), 실패하면 예외를 던진다."""

    def upload(path: Path, key: str) -> None:
        """로컬 판 파일 하나를 키로 올린다."""
        client.upload_file(str(path), bucket, key)

    return upload


def make_s3_downloader(client: Any, bucket: str) -> Downloader:
    """S3의 판을 로컬 파일로 받는 함수를 만든다(#487, 일부 단계만 건너뛸 때 지난 판을 바탕으로 쓴다)."""

    def download(key: str, path: Path) -> None:
        """키의 판 하나를 로컬 파일로 받는다."""
        client.download_file(bucket, key, str(path))

    return download


def duckdb_key(data_sync_run_id: str) -> str:
    """실행 번호의 판이 S3에 놓일 키."""
    return f"{DUCKDB_KEY_PREFIX}finance-{data_sync_run_id}.duckdb"


def _remove_leftovers(duckdb_dir: Path) -> None:
    """이전 실행이 남긴 판 파일을 지운다(#339). 하나에 수백 MB라 쌓이면 작업 볼륨이 찬다. 지우지 못해도 적재는 계속한다."""
    try:
        paths = list(duckdb_dir.iterdir()) if duckdb_dir.is_dir() else []
    except OSError:
        logger.warning("이전 실행이 남긴 판 파일 목록을 읽지 못함", exc_info=True)
        return
    for path in paths:
        if not LEFTOVER_PATTERN.fullmatch(path.name):
            continue
        try:
            if time.time() - path.stat().st_mtime < LEFTOVER_AGE_SECONDS:
                continue
            if path.is_dir():  # DuckDB가 만든 임시 폴더
                shutil.rmtree(path)
            else:
                path.unlink()
            logger.info("이전 실행이 남긴 판 파일을 지웠다: file=%s", path.name)
        except OSError:
            logger.warning("이전 실행이 남긴 판 파일을 지우지 못함: file=%s", path.name, exc_info=True)


TIMING_FIELDS = ("step", "startedAt", "finishedAt", "seconds", "ok")


class _Timings:
    """적재 단계별 시작·종료 시각과 걸린 시간(#487). 어디가 오래 걸리는지 보려고 로그와 결과에 남긴다.

    항목은 `{ step, startedAt, finishedAt, seconds, ok, skipped }`이다. 시각은 UTC ISO-8601. `ok`는 예외가 그 단계 밖으로
    나오지 않았다는 뜻이고, `skipped`는 바뀌지 않아 건너뛴 단계인지다(job-shell 단계는 늘 false)."""

    def __init__(self, job_id: str):
        self.job_id = job_id
        self.items: list[dict[str, Any]] = []

    def step(self, name: str):
        """단계 하나를 잰다. 예외는 그대로 올리고 `ok`만 false로 남긴다. 작업 흐름은 바꾸지 않는다."""
        return _TimedStep(self, name)

    def add_loader(self, stats: dict) -> None:
        """적재기가 돌려준 세부 단계 시간을 `load.<단계>`로 붙인다. 모양이 다르면 버린다(진단용이라 작업을 실패시키지 않음)."""
        raw = stats.get("timings")
        if raw is None:
            return
        if not isinstance(raw, list) or any(not _valid_timing(item) for item in raw):
            logger.warning("적재기 단계 시간이 계약과 달라 버림: job_id=%s", self.job_id)
            return
        for item in raw:
            self.items.append({**{k: item.get(k) for k in TIMING_FIELDS}, "step": f"load.{item['step']}",
                               "skipped": item.get("skipped", False)})

    def summary(self) -> str:
        """로그 한 줄 요약: `collect=12.3s, load=4500.0s, ...`."""
        return ", ".join(f"{t['step']}={t['seconds']:.1f}s" for t in self.items)


class _TimedStep:
    """`_Timings.step`이 돌려주는 with 블록."""

    def __init__(self, timings: _Timings, name: str):
        self.timings = timings
        self.name = name

    def __enter__(self):
        self.started = datetime.now(timezone.utc)
        self.t0 = time.monotonic()
        return self

    def __exit__(self, exc_type, exc, tb):
        seconds = round(time.monotonic() - self.t0, 3)
        ok = exc_type is None
        self.timings.items.append({"step": self.name, "startedAt": self.started.isoformat(timespec="seconds"),
                                   "finishedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                   "seconds": seconds, "ok": ok, "skipped": False})
        logger.info("적재 단계 시간: job_id=%s step=%s seconds=%.1f ok=%s", self.timings.job_id, self.name, seconds, ok)
        return False


def _valid_timing(item: Any) -> bool:
    """적재기 단계 시간 항목이 계약 모양인지. 단계 이름은 문자열, 걸린 시간은 0 이상 숫자(bool 제외), `skipped`는 있으면 bool."""
    return (isinstance(item, dict) and isinstance(item.get("step"), str) and item["step"].strip() != ""
            and type(item.get("seconds")) in (int, float) and item["seconds"] >= 0
            and type(item.get("skipped", False)) is bool)


def _is_missing_api_key(error: BaseException) -> bool:
    """수집기가 API 키가 없어 멈췄는지. 키가 없으면 수집기는 메시지에 변수명을 담아 SystemExit를 던진다."""
    return "OPENDART_API_KEY" in str(error)


def make_data_sync_pipeline(
    data_dir: str,
    collect: Collector = _default_collect,
    load: Loader = _default_load,
    upload: Uploader | None = None,
    duckdb_dir: str | None = None,
    download: Downloader | None = None,
    lock_wait_seconds: float = LOCK_WAIT_SECONDS,
) -> PipelineFn:
    """데이터 적재 파이프라인을 만든다. 수집기·적재기·업로드는 테스트에서 가짜로 바꿔 끼운다.
    `duckdb_dir`가 없으면 판은 `<data_dir>/duckdb`에 만든다.
    앞 적재가 잠금을 쥐고 있으면 `lock_wait_seconds`까지만 기다리고 실패한다(#874).

    payload: `data_sync_run_id`, `corp_codes`(DART 고유번호 목록), `start`·`end`(`yyyy-MM-dd`), 선택 `active_version`
    (`data_version_id`·`duckdb_path`·`stage_fingerprints`, 비교 기준 판)·`force`(#487)·`companies`(#902, 대상 회사의
    `corp_code`·`short_name`·`name`·`stock_code`·`news_queries`).

    `companies`가 있으면 수집기에는 회사마다 `company=`로, 적재기에는 `companies=`로 넘긴다. 둘 다 그 인자를 받을 때만이다.

    비교 기준 판과 지문이 있고 `force`가 아니면 적재기에 `previous`(`dataVersionId`·`stageFingerprints`·`fetchDuckdb`)를
    넘긴다. `fetchDuckdb()`는 지난 판 파일을 로컬로 받아 그 경로를 돌려주며, 부를 때만 받는다(다 건너뛰는 날은 받지 않음).
    돌려준 파일은 읽기 전용이다(로컬은 활성 판 파일 그 자체). 바뀐 부분은 새 판 파일에만 쓴다.
    적재기가 `unchanged: true`를 돌려주면 새 판을 올리지 않고 `{ "unchanged": true, "basedOnDataVersionId", ... }`를
    돌려준다. 새 판이면 적재기의 `stageFingerprints`·`stages`를 결과에 함께 싣는다.
    결과: `{ "duckdbPath", "filings", "replaced", "collected", "failedSteps", "rawOnly", "parsePending", "embed",
    "documentList", "loaded", "timings" }`. `loaded`는 단계별 적재 건수(`prelim`·`market`·`news`·`disclosures`)다. `timings`는 단계별 시간 목록이다(job-shell 단계 `collect`·`load`·`upload`와
    적재기 세부 단계 `load.<단계>`, #487).
    `duckdbPath`는 upload가 있으면(운영) S3 키, 없으면(로컬) 파드 안 파일 경로다.
    """
    root = Path(data_dir)
    versions_dir = Path(duckdb_dir) if duckdb_dir else root / "duckdb"
    lock = threading.Lock()

    def run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        """수집부터 새 판 파일까지 잠금 안에서 한다(원본 폴더를 실행끼리 나눠 쓰므로).

        잠금을 기한 없이 기다리면, 실행 상한을 넘겨 멈춘 적재가 잠금을 쥔 동안 다음 적재도 상한까지 실행 자리를 잡고
        그다음 적재도 그렇게 되어 자료 준비가 쓸 자리가 모두 막힌다(#874, PR #876 리뷰). 그래서 기한을 두고, 못 잡으면 바로
        실패해 자리를 놓는다. 멈춘 스레드가 잡는 자리는 하나로 남고, 워커를 다시 배포하면 풀린다.
        """
        if not lock.acquire(timeout=lock_wait_seconds):
            logger.warning("앞 적재가 잠금을 놓지 않아 시작하지 못했다: job_id=%s, wait=%s초", ctx.job_id, lock_wait_seconds)
            raise PipelineError(LOCK_BUSY_MESSAGE)
        try:
            return _run(ctx, payload)
        finally:
            lock.release()

    def _run(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
        """회사별 수집 → 받아 둔 zip 전체로 새 DuckDB 파일."""
        raw_dir = root / "raw"
        out = versions_dir / f"finance-{payload['data_sync_run_id']}.duckdb"
        start = str(payload["start"]).replace("-", "")
        end = str(payload["end"]).replace("-", "")
        if upload is not None:  # 없으면(로컬) 이 폴더의 파일이 실제 판이다
            _remove_leftovers(out.parent)
        timings = _Timings(ctx.job_id)

        # 대상 회사 정보(#902). 이전 backend는 보내지 않는다(그때는 고유번호만으로 수집)
        companies: list[dict[str, Any]] = list(payload.get("companies") or [])
        companies_by_code = {c["corp_code"]: c for c in companies}
        collected: dict[str, dict] = {}
        try:
            with timings.step("collect"):
                for corp_code in payload["corp_codes"]:
                    company = companies_by_code.get(corp_code)
                    if company is not None and _accepts_keyword(collect, "company"):
                        collected[corp_code] = collect(corp_code, start, end, raw_dir, company=company)
                    else:
                        collected[corp_code] = collect(corp_code, start, end, raw_dir)
        # 수집기는 네트워크·API 오류를 여러 종류로 던지고, API 키가 없으면 SystemExit를 던진다(명령줄 도구로 만들어져서).
        # SystemExit는 Exception이 아니라 그냥 두면 작업 실행기 스레드까지 올라가므로 여기서 함께 잡는다.
        except (Exception, SystemExit) as e:
            if _is_missing_api_key(e):
                raise PipelineError(API_KEY_MISSING_MESSAGE) from e
            logger.exception("DART 수집 실패: job_id=%s", ctx.job_id)
            raise PipelineError(COLLECT_FAILED_MESSAGE) from e

        zips = sorted((raw_dir / "dart_xbrl").glob("*/*.zip"))
        if not zips:
            raise PipelineError(NOTHING_TO_LOAD_MESSAGE)
        out.parent.mkdir(parents=True, exist_ok=True)
        previous, base_file = _previous(payload, out, download)
        try:
            with timings.step("load"):
                kwargs = _load_kwargs(load, previous, companies)
                if previous is not None and "previous" not in kwargs:
                    logger.info("적재기가 건너뛰기를 지원하지 않아 전체를 다시 만든다: job_id=%s", ctx.job_id)
                stats = load(out, zips, list(payload["corp_codes"]), **kwargs)
            timings.add_loader(stats)
            warnings = _document_warnings(stats)
            unchanged = stats.get("unchanged") is True
            if unchanged and previous is None:
                raise ValueError("unchanged without a previous version")
            documents = {} if unchanged else _documents(stats)
        except (Exception, SystemExit) as e:
            logger.exception("DuckDB 적재 실패: job_id=%s", ctx.job_id)
            raise PipelineError(LOAD_FAILED_MESSAGE) from e
        finally:
            _remove_quietly(base_file, ctx.job_id)
        fingerprints = _stage_fingerprints(stats, ctx.job_id)
        stages = _stages(stats, ctx.job_id)

        if unchanged:
            # 새 판이 없으니 올리지 않는다. 적재기가 만들다 만 파일이 있으면 지운다
            _remove_quietly(out, ctx.job_id)
            logger.info("단계별 입력이 모두 지난 판과 같아 새 판을 만들지 않음: job_id=%s, basedOn=%s",
                        ctx.job_id, previous["dataVersionId"])
            logger.info("적재 단계 시간 요약: job_id=%s %s", ctx.job_id, timings.summary())
            return {
                "unchanged": True,
                "basedOnDataVersionId": previous["dataVersionId"],
                "filings": stats.get("filings"),
                "replaced": stats.get("replaced"),
                "collected": collected,
                **warnings,
                "stageFingerprints": fingerprints,
                "stages": stages,
                "timings": timings.items,
            }

        location = str(out)
        if upload is not None:
            key = duckdb_key(str(payload["data_sync_run_id"]))
            try:
                with timings.step("upload"):
                    upload(out, key)
            except Exception as e:
                # 판은 다 올라간 뒤에만 쓴다. 실패하면 작업이 실패하고 이전 판이 계속 쓰인다. 로컬 파일은 하루 남겨 원인을 볼 수 있게 한다
                logger.exception("DuckDB 판 업로드 실패: job_id=%s", ctx.job_id)
                raise PipelineError(UPLOAD_FAILED_MESSAGE) from e
            location = key
            # 판은 이미 S3에 있으니 파드 안 파일을 못 지워도 작업은 성공이다. 지우지 못한 파일은 로그로 남긴다(다음 적재에 영향 없음)
            try:
                out.unlink(missing_ok=True)
            except OSError:
                logger.warning("올린 DuckDB 판의 로컬 파일을 지우지 못함: job_id=%s, file=%s", ctx.job_id, out.name, exc_info=True)

        logger.info("적재 단계 시간 요약: job_id=%s %s", ctx.job_id, timings.summary())
        return {
            "duckdbPath": location,
            "filings": stats.get("filings"),
            "replaced": stats.get("replaced"),
            "collected": collected,
            **warnings,
            **documents,
            "loaded": _loaded(stats),
            "stageFingerprints": fingerprints,
            "stages": stages,
            "timings": timings.items,
        }

    def _previous(payload: dict[str, Any], out: Path,
                  download: Downloader | None) -> tuple[dict[str, Any] | None, list[Path]]:
        """적재기에 넘길 지난 판 정보와, 받은 지난 판 파일을 담을 목록(끝나면 지운다).

        `force`이거나 비교 기준 판·지문이 없으면 None이라 적재기가 전체를 다시 만든다."""
        active = payload.get("active_version")
        fetched: list[Path] = []
        if payload.get("force") or not active or not active.get("stage_fingerprints"):
            return None, fetched
        version_id = int(active["data_version_id"])
        location = str(active["duckdb_path"])

        def fetch_duckdb() -> Path:
            """지난 판 파일의 로컬 경로. 운영(S3)은 이번 판 옆에 받아 오고, 로컬은 그 파일을 그대로 쓴다.

            로컬의 판 위치는 만들 때 돌려준 경로(`str(out)`) 그대로라, 상대 경로여도 같은 작업 디렉터리 기준이다.
            작업 폴더를 다시 붙이지 않는다(`data`면 `data/data/...`가 된다)."""
            if download is None:
                return Path(location)
            target = out.parent / f"base-{version_id}.duckdb"
            if target not in fetched:
                download(location, target)
                fetched.append(target)
            return target

        return {"dataVersionId": version_id, "stageFingerprints": dict(active["stage_fingerprints"]),
                "fetchDuckdb": fetch_duckdb}, fetched

    return run


def _remove_quietly(paths: Path | list[Path], job_id: str) -> None:
    """임시로 받은 지난 판·쓰지 않을 판 파일을 지운다. 지우지 못해도 작업 결과에는 영향이 없어 로그만 남긴다."""
    for path in paths if isinstance(paths, list) else [paths]:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("임시 판 파일을 지우지 못함: job_id=%s, file=%s", job_id, path.name, exc_info=True)
