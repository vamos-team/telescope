import asyncio
import contextvars
import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from opentelemetry import context as trace_context, trace

from job_shell.jobs.models import JobType
from job_shell import llm as job_llm
from job_shell.jobs.pipeline import JobContext, PipelineError, PipelineFn
from job_shell.jobs.registry import PipelineRegistry
from job_shell.jobs.repository import JobRepository
from job_shell.metrics import (CURRENT_JOB_TYPE, JOB_HELD_AFTER_TIMEOUT, JOB_QUEUE_DEPTH, JOB_RUN, JOB_RUNNING,
                               JOB_WAIT)

logger = logging.getLogger(__name__)

GENERIC_ERROR_MESSAGE = "작업 처리 중 오류가 발생했습니다."
START_ERROR_MESSAGE = "작업을 시작하지 못했습니다."
SHUTDOWN_ERROR_MESSAGE = "서버 종료로 작업이 중단되었습니다."
TIMEOUT_ERROR_MESSAGE = "작업 시간이 초과되었습니다. 다시 시도해 주세요."
MAX_ERROR_MESSAGE_LENGTH = 500

T = TypeVar("T")


class WorkerUnavailableError(Exception):
    """종료 중이거나 시작 전이라 작업을 받을 수 없다."""


class StatusSink(Protocol):
    """작업 상태를 남기는 곳. HTTP로 받은 작업은 파드 안 SQLite 저장소(JobRepository), Kafka로 받은 작업은 상태 토픽
    발행기(`job_shell.kafka.status.KafkaStatusSink`, #214)다. 워커는 어느 쪽인지 모르고 이 세 메서드만 부른다."""

    def mark_running(self, job_id: str) -> bool: ...

    def mark_succeeded(self, job_id: str, result_json: str) -> Any: ...

    def mark_failed(self, job_id: str, error_message: str) -> Any: ...


@dataclass(frozen=True)
class QueuedJob:
    job_type: JobType
    context: JobContext
    payload: dict[str, Any]
    # 큐에 들어온 때(time.monotonic). 기다린 시간 지표(job_wait_seconds, #295)에 쓴다
    enqueued_at: float = field(default_factory=time.monotonic)
    # 상태를 남기는 곳. 없으면 워커의 저장소(SQLite)다
    sink: StatusSink | None = None
    # 요청이 브로커에 남아 있어 다시 전달되는 작업(Kafka, #214). 종료하거나 시작 상태를 남기지 못하면 FAILED를 남기지 않고
    # 그대로 둔다. 받은 쪽이 커밋하지 않았으므로 다른 파드(또는 다시 뜬 이 파드)가 같은 요청을 다시 받아 실행한다
    redeliverable: bool = False
    # 작업을 받은 요청의 추적 문맥. 워커가 같은 추적에 이어 붙인다
    trace_parent: Any = field(default_factory=trace_context.get_current, compare=False)


@dataclass(frozen=True)
class _PendingFinal:
    """파이프라인은 끝났지만 최종 상태 저장에 실패한 작업. 저장만 다시 시도한다."""

    job_id: str
    succeeded: bool
    value: str  # succeeded면 result_json, 아니면 error_message
    sink: StatusSink


def _mark_span_failed() -> None:
    trace.get_current_span().set_status(trace.StatusCode.ERROR)


# LLM API 키 모양(OpenAI `sk-…`, Anthropic `sk-ant-…`). 오류 문구에 섞여도 저장·상태 이벤트에 남기지 않는다(#986)
_SECRET = re.compile(r"sk-[A-Za-z0-9_\-]{4,}")


def _safe_message(message: str) -> str:
    """사용자에게 보일 실패 문구를 다듬는다. 비면 일반 문구, API 키 모양은 가리고, 길이를 자른다."""
    message = _SECRET.sub("sk-***", message.strip())
    if not message:
        return GENERIC_ERROR_MESSAGE
    return message[:MAX_ERROR_MESSAGE_LENGTH]


class _TimeLimitExceeded(Exception):
    """실행 시간 상한을 넘겨 이미 FAILED로 끝낸 작업."""


class JobWorker:
    """in-process 큐 + 고정 개수 워커. 워커 수가 곧 동시 실행 상한이다.

    - submit은 요청 스레드(동기 핸들러의 스레드 풀)에서 불리므로 이벤트 루프로 넘겨 큐에 넣는다.
    - 저장소 호출은 이벤트 루프를 막지 않도록 스레드에서 실행한다.
    - 실행 전 저장 실패는 파이프라인을 돌리지 않고 FAILED로 끝낸다. 실행 후 최종 저장 실패는
      결과를 보관해 저장만 다시 시도한다(파이프라인 재실행 없음).
    - 종료 시 새 작업을 받지 않고, 실행 중인 작업을 shutdown_timeout까지 기다린다.
      넘기면 FAILED로 기록한다. 큐에서 기다리던 작업은 QUEUED로 남아 재시작 시 FAILED가 된다.
    - time_limits에 있는 작업 종류는 실행 시간이 상한을 넘으면 FAILED로 끝내고 늦게 온 결과는 버린다(#332).
      스레드는 강제로 끊을 수 없어, 실행 자리는 파이프라인이 실제로 끝날 때 비운다.
    - dedicated에 있는 작업 종류는 자기 전용 큐와 전용 워커(그 개수만큼)로만 돈다(#579). 공용 워커(concurrency)는
      나머지 종류만 꺼낸다. 그래서 긴 작업(분석·질문 생성)이 공용 자리를 모두 차지해도 사용자가 기다리는
      짧은 작업(카드 구성)은 바로 시작한다. 전용 자리가 다 차면 그 종류끼리만 줄을 선다.
    - 상태는 작업마다 정한 곳(QueuedJob.sink)에 남긴다. HTTP로 받은 작업은 SQLite 저장소, Kafka로 받은 작업은 상태 토픽이다(#214).
      Kafka 작업(redeliverable)은 종료·시작 실패 때 FAILED를 남기지 않는다. 커밋하지 않은 요청을 다른 파드가 다시 받는다.

    큐 길이는 제한하지 않는다(한도 초과 시 429 응답 여부는 ai-contract 2.8 열림).
    """

    def __init__(
        self,
        repository: JobRepository,
        registry: PipelineRegistry,
        concurrency: int,
        *,
        shutdown_timeout: float,
        store_retry_attempts: int,
        store_retry_delay: float,
        pending_retry_interval: float,
        time_limits: Mapping[JobType, float] | None = None,
        dedicated: Mapping[JobType, int] | None = None,
    ) -> None:
        self._repository = repository
        self._registry = registry
        self._concurrency = concurrency
        self._shutdown_timeout = shutdown_timeout
        self._store_retry_attempts = store_retry_attempts
        self._store_retry_delay = store_retry_delay
        self._pending_retry_interval = pending_retry_interval
        self._time_limits = dict(time_limits or {})
        # 전용 자리가 1개 이상인 종류만 따로 돈다. 0이면 공용 자리를 같이 쓴다(이전 동작)
        self._dedicated = {job_type: n for job_type, n in (dedicated or {}).items() if n > 0}
        # 파이프라인 전용 풀. 멈춘 파이프라인이 상태 저장(기본 풀)을 막지 않게 나눈다. 공용·전용 자리를 합한 크기다
        self._pipeline_pool = ThreadPoolExecutor(
            max_workers=concurrency + sum(self._dedicated.values()), thread_name_prefix="pipeline")

        # 공용 큐와 전용 종류별 큐. 각 큐는 자기 워커만 꺼낸다
        self._queue: asyncio.Queue[QueuedJob] = asyncio.Queue()
        self._dedicated_queues: dict[JobType, asyncio.Queue[QueuedJob]] = {
            job_type: asyncio.Queue() for job_type in self._dedicated}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stopping: asyncio.Event | None = None
        self._accepting = False
        self._tasks: list[asyncio.Task] = []
        self._retry_task: asyncio.Task | None = None
        self._running: dict[asyncio.Task, QueuedJob] = {}  # 워커 task → 실행 중인 작업
        self._pending: dict[str, _PendingFinal] = {}

    @property
    def is_accepting(self) -> bool:
        return self._accepting

    def supports(self, job_type: JobType) -> bool:
        """이 작업 종류를 실행할 파이프라인이 등록돼 있는지."""
        return self._registry.supports(job_type)

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stopping = asyncio.Event()
        self._tasks = [asyncio.create_task(self._run_forever(self._queue)) for _ in range(self._concurrency)]
        for job_type, count in self._dedicated.items():
            queue = self._dedicated_queues[job_type]
            self._tasks += [asyncio.create_task(self._run_forever(queue)) for _ in range(count)]
        self._retry_task = asyncio.create_task(self._retry_pending_forever())
        self._accepting = True

    def submit(self, job: QueuedJob) -> None:
        """어느 스레드에서 불러도 된다."""
        if not self._accepting or self._loop is None:
            raise WorkerUnavailableError
        queue = self._dedicated_queues.get(job.job_type, self._queue)
        depth = JOB_QUEUE_DEPTH.labels(self._lane(job.job_type), job.job_type.value)
        depth.inc()
        try:
            self._loop.call_soon_threadsafe(queue.put_nowait, job)
        except RuntimeError as e:  # 루프가 이미 닫혔다
            depth.dec()
            raise WorkerUnavailableError from e

    def _lane(self, job_type: JobType) -> str:
        """지표 라벨: 전용 자리로 도는 종류면 dedicated, 아니면 shared."""
        return "dedicated" if job_type in self._dedicated else "shared"

    async def stop(self) -> None:
        self._accepting = False
        if self._stopping is not None:
            self._stopping.set()

        if self._tasks:
            _, unfinished = await asyncio.wait(self._tasks, timeout=self._shutdown_timeout)
            timed_out = [self._running[t] for t in unfinished if t in self._running]
            for task in unfinished:
                task.cancel()
            await asyncio.gather(*unfinished, return_exceptions=True)
            for job in timed_out:
                job_id = job.context.job_id
                if job.redeliverable:
                    # 커밋하지 않은 요청이라 다른 파드가 다시 받는다. 여기서 FAILED를 남기면 다시 실행한 결과를 덮는다
                    logger.warning("종료 대기 시간 초과로 작업을 중단했다(다시 전달 대기): job_id=%s", job_id)
                    continue
                logger.warning("종료 대기 시간 초과로 작업을 중단했다: job_id=%s", job_id)
                await self._finalize(self._sink(job), job_id, succeeded=False, value=SHUTDOWN_ERROR_MESSAGE)
        self._tasks = []
        self._pipeline_pool.shutdown(wait=False)

        if self._retry_task is not None:
            self._retry_task.cancel()
            await asyncio.gather(self._retry_task, return_exceptions=True)
            self._retry_task = None
        await self._flush_pending()
        if self._pending:
            # 저장하지 못한 작업은 RUNNING으로 남고, 재시작 시 FAILED로 정리된다
            logger.error("최종 상태를 저장하지 못한 채 종료한다: %d건", len(self._pending))

    async def _run_forever(self, queue: "asyncio.Queue[QueuedJob]") -> None:
        """한 워커. 맡은 큐(공용 또는 한 종류의 전용 큐)에서만 꺼낸다."""
        while True:
            job = await self._next_job(queue)
            if job is None:
                return
            task = asyncio.current_task()
            self._running[task] = job
            running = JOB_RUNNING.labels(self._lane(job.job_type), job.job_type.value)
            running.inc()
            try:
                await self._execute(job)
            except Exception:
                logger.exception("작업 처리 중 예상하지 못한 오류: job_id=%s", job.context.job_id)
            finally:
                running.dec()
                self._running.pop(task, None)
                queue.task_done()

    async def _next_job(self, queue: "asyncio.Queue[QueuedJob]") -> QueuedJob | None:
        """맡은 큐에서 다음 작업을 꺼낸다. 종료가 시작되면 None."""
        assert self._stopping is not None
        if self._stopping.is_set():
            return None
        get = asyncio.ensure_future(queue.get())
        stop = asyncio.ensure_future(self._stopping.wait())
        try:
            await asyncio.wait({get, stop}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop.cancel()
            if not get.done():
                get.cancel()
        if get.cancelled() or not get.done():
            return None
        job = get.result()
        JOB_QUEUE_DEPTH.labels(self._lane(job.job_type), job.job_type.value).dec()
        if self._stopping.is_set():
            # 종료 중에 꺼낸 작업은 시작하지 않는다. DB에 QUEUED로 남아 재시작 시 정리된다
            queue.task_done()
            return None
        return job

    def _sink(self, job: QueuedJob) -> StatusSink:
        """작업 상태를 남길 곳. 따로 주지 않았으면 이 워커의 저장소다."""
        return job.sink if job.sink is not None else self._repository

    async def _execute(self, job: QueuedJob) -> None:
        """작업 전체를 요청의 추적에 이어 붙인다. 파이프라인 스레드와 실패 로그가 같은 추적 ID를 갖는다."""
        token = trace_context.attach(job.trace_parent)
        CURRENT_JOB_TYPE.set(job.job_type.value)
        # 관리자 AI 설정(#988): 이 작업의 LLM 설정을 담는다. 파이프라인 스레드로도 이어진다(copy_context)
        llm_tokens = job_llm.begin(job.payload)
        try:
            with trace.get_tracer(__name__).start_as_current_span(
                    f"job {job.job_type.value}", attributes={"job.id": job.context.job_id}, record_exception=False):
                await self._run_job(job)
        finally:
            job_llm.end(llm_tokens)
            trace_context.detach(token)

    async def _run_job(self, job: QueuedJob) -> None:
        job_id = job.context.job_id
        sink = self._sink(job)
        try:
            started = await self._store(sink.mark_running, job_id)
        except Exception:
            if job.redeliverable:
                # 실행하지 않았고 커밋도 하지 않았다. FAILED를 남기지 않아야 다시 받은 요청이 정상으로 돈다
                logger.warning("작업 시작 상태를 남기지 못해 실행하지 않았다(다시 전달 대기): job_id=%s", job_id)
                return
            logger.exception("작업 시작 상태 저장 실패: job_id=%s", job_id)
            await self._finalize(sink, job_id, succeeded=False, value=START_ERROR_MESSAGE)
            return
        if not started:
            return

        job_type = job.job_type.value
        run_started = time.monotonic()
        JOB_WAIT.labels(job_type).observe(run_started - job.enqueued_at)
        try:
            fn = self._registry.get(job.job_type)
            result = job_llm.annotate(await self._run_with_limit(fn, job))   # 실제로 쓴 LLM을 결과에 남긴다(#988)
            result_json = json.dumps(result, ensure_ascii=False)
        except _TimeLimitExceeded:
            _mark_span_failed()  # 이미 FAILED로 끝냈다. 실행 시간과 자리 점유 시간은 _run_with_limit가 남겼다
        except PipelineError as e:
            _mark_span_failed()
            JOB_RUN.labels(job_type, "failed").observe(time.monotonic() - run_started)
            logger.warning("파이프라인 실패: job_id=%s", job_id)
            # 파이프라인이 LLM 설정 오류를 자기 문구로 바꿔 던져도 설정 오류 문구를 먼저 남긴다(#1028)
            message = job_llm.config_error() or e.user_message
            await self._finalize(sink, job_id, succeeded=False, value=_safe_message(message))
        except Exception:
            _mark_span_failed()
            JOB_RUN.labels(job_type, "failed").observe(time.monotonic() - run_started)
            logger.exception("파이프라인 예외: job_id=%s", job_id)
            message = job_llm.config_error()
            await self._finalize(sink, job_id, succeeded=False,
                                 value=_safe_message(message) if message else GENERIC_ERROR_MESSAGE)
        else:
            JOB_RUN.labels(job_type, "succeeded").observe(time.monotonic() - run_started)
            await self._finalize(sink, job_id, succeeded=True, value=result_json)

    async def _run_with_limit(self, fn: PipelineFn, job: QueuedJob) -> dict[str, Any]:
        """파이프라인을 스레드에서 실행한다. 상한을 넘으면 작업을 바로 FAILED로 끝내고, 스레드가 끝날 때까지 자리를 잡아 둔다.

        자리를 먼저 비우면 멈춘 파이프라인이 계속 도는 채로 다음 작업을 꺼내, 시작하지도 못한 작업이 RUNNING으로 보인다.
        LLM 호출 자체의 타임아웃은 파이프라인(ai)이 건다.
        """
        job_id = job.context.job_id
        limit = self._time_limits.get(job.job_type)
        started = time.monotonic()
        run = asyncio.get_running_loop().run_in_executor(
            self._pipeline_pool, contextvars.copy_context().run, fn, job.context, job.payload
        )
        try:
            done, _ = await asyncio.wait({run}, timeout=limit)
            if done:
                return run.result()
            logger.warning("실행 시간 상한 초과: job_id=%s, limit=%s초", job_id, limit)
            timed_out = time.monotonic()
            JOB_RUN.labels(job.job_type.value, "timeout").observe(timed_out - started)
            await self._finalize(self._sink(job), job_id, succeeded=False, value=TIMEOUT_ERROR_MESSAGE)
            await asyncio.wait({run})
            JOB_HELD_AFTER_TIMEOUT.labels(job.job_type.value).observe(time.monotonic() - timed_out)
            error = run.exception()  # 늦게 온 결과·예외는 쓰지 않는다
            logger.info("상한을 넘긴 파이프라인이 끝났다: job_id=%s, error=%s", job_id, type(error).__name__ if error else None)
            raise _TimeLimitExceeded
        finally:
            run.cancel()  # 종료로 취소됐을 때만 의미가 있다. 끝난 실행에는 영향이 없다

    async def _finalize(self, sink: StatusSink, job_id: str, succeeded: bool, value: str) -> None:
        """최종 상태를 남긴다. 실패하면 결과를 보관해 두고 저장만 다시 시도한다(파이프라인은 다시 돌리지 않음)."""
        fn = sink.mark_succeeded if succeeded else sink.mark_failed
        try:
            await self._store(fn, job_id, value)
        except Exception:
            logger.exception("최종 상태 저장 실패, 복구 재시도 대기: job_id=%s", job_id)
            self._pending[job_id] = _PendingFinal(job_id, succeeded, value, sink)

    async def _store(self, fn: Callable[..., T], *args: Any) -> T:
        """저장소 호출을 스레드에서 실행하고, 실패하면 정해진 횟수만큼 다시 시도한다."""
        for attempt in range(1, self._store_retry_attempts + 1):
            try:
                return await asyncio.to_thread(fn, *args)
            except Exception:
                if attempt == self._store_retry_attempts:
                    raise
                logger.warning("저장소 호출 실패, 재시도 %d/%d", attempt, self._store_retry_attempts)
                await asyncio.sleep(self._store_retry_delay * 2 ** (attempt - 1))
        raise AssertionError("unreachable")

    async def _retry_pending_forever(self) -> None:
        while True:
            await asyncio.sleep(self._pending_retry_interval)
            await self._flush_pending()

    async def _flush_pending(self) -> None:
        for pending in list(self._pending.values()):
            fn = pending.sink.mark_succeeded if pending.succeeded else pending.sink.mark_failed
            try:
                await asyncio.to_thread(fn, pending.job_id, pending.value)
            except Exception:
                logger.warning("최종 상태 저장 재시도 실패: job_id=%s", pending.job_id)
                continue
            self._pending.pop(pending.job_id, None)
            logger.info("최종 상태 저장 복구: job_id=%s", pending.job_id)
