"""Claude 비전 모델로 동작하는 VLM 처리기(#983). `LLM_PROVIDER=anthropic`이면 `vision.from_env`가 이것을 만든다.

작업 지시문·출력 형식·답 읽기(TASKS)는 OpenAI 처리기와 같은 것을 쓴다. 요청·응답 모양만 Messages API에 맞춘다.
- 차트→표, 쪽 옮기기는 JSON 스키마(output_config.format)로 받는다. 형식이 맞지 않으면 VisionFormatError.
- 답이 끝나지 않았거나(max_tokens) 거절(refusal)이면 VisionFormatError. parsers의 VisionRunner가 그 영역을 needs_vision으로 둔다.
- 요청 한도 초과(429), 연결 오류, 5xx는 SDK가 재시도한다(max_retries).
- 로그에는 작업, 쪽, 모델, 토큰 수, 걸린 시간만 남긴다. API 키와 문서 내용은 남기지 않는다.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

from parsers.vision import VisionRequest, VisionResult
from vision.llm import claude_request, note_used
from vision.openai_handler import TASKS, Usage, VisionFormatError

log = logging.getLogger(__name__)


class ClaudeVisionHandler:
    """VisionHandler 구현. 인스턴스 하나를 여러 문서에 다시 써도 된다(usage는 누적)."""

    def __init__(self, api_key: Optional[str] = None, *, model: str, timeout: float = 60.0, max_retries: int = 3,
                 client: Any = None):
        if client is None:
            from anthropic import Anthropic
            if not api_key:
                raise ValueError("Anthropic API 키가 없음")
            client = Anthropic(api_key=api_key, timeout=timeout, max_retries=max_retries)
        self.client = client
        self.model = model
        self.usage = Usage()
        self._lock = threading.Lock()

    def build_request(self, req: VisionRequest) -> dict:
        """작업의 지시문·스키마·출력 상한으로 Messages API 요청 본문을 만든다."""
        spec = TASKS[req.task]
        return claude_request(self.model, spec.prompt, req.image_png, spec.schema, spec.max_output_tokens)

    def __call__(self, req: VisionRequest) -> VisionResult:
        """그림 하나를 보내 작업 결과로 읽는다. 토큰은 캐시로 읽고 쓴 입력까지 더해 센다."""
        spec = TASKS[req.task]
        note_used("anthropic", self.model)
        t0 = time.perf_counter()
        resp = self.client.messages.create(**self.build_request(req))
        secs = time.perf_counter() - t0
        u = getattr(resp, "usage", None)
        tin = sum(getattr(u, n, 0) or 0 for n in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        tout = getattr(u, "output_tokens", 0) or 0
        with self._lock:
            self.usage.calls += 1
            self.usage.input_tokens += tin
            self.usage.output_tokens += tout
        log.info("vision %s p%s model=%s in=%d out=%d %.1fs", req.task.value, req.page, self.model, tin, tout, secs)
        stop = getattr(resp, "stop_reason", "") or ""
        if stop not in ("end_turn", "stop_sequence"):
            raise VisionFormatError(f"응답이 끝나지 않음: {stop}".strip())
        text = "".join(getattr(b, "text", "") or "" for b in resp.content or [] if b.type == "text")
        return spec.parse(text)
