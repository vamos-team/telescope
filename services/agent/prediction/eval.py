"""예상 질문 생성의 고정 평가(docs/ai/agent-prediction.md 평가 장).

고정 입력(`golden/question_inputs.json`)을 질문 생성(⑤ 생성 → 다시 쓰기 → ⑥ 확인)에 넣어 N번 돌리고,
살아남은 질문 수(다시 쓰기 뒤)·첫 초안의 근거 표기 통과율과 숫자 검증 통과율·토큰을 잰다. 프롬프트·모델을 바꿔 전후를 비교하고,
실행마다 흔들리는 정도(잡음)보다 차이가 큰지 알려준다. pytest에 넣지 않는다: API 키가 필요하고 비용이 들며 결과가 매번 다르다.

실행(services/agent에서, LLM_PROVIDER의 키(OPENAI_API_KEY 또는 ANTHROPIC_API_KEY)는 환경변수로):
    PYTHONPATH=.:../../libs/job-shell python -m prediction.eval [N] [--after-prompt 파일] [--after-model 모델] [--judge]
`--after-*`가 없으면 현재 설정끼리 두 번 재서 잡음만 본다. `--judge`는 이름을 가린 두 결과를 LLM이 비교한다.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prediction import pipeline as P
from prediction import questions as Q

GOLDEN = Path(__file__).parent / "golden" / "question_inputs.json"
DEFAULT_RUNS = 6
METRICS = ("survived", "cite_ok", "number_ok", "tokens_in", "tokens_out")


def load_inputs(path: Path = GOLDEN) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


_used = threading.local()


def _count(model: str, elapsed: float, usage: object | None) -> None:
    """LLM 호출마다 이 스레드가 쓴 토큰을 더한다. 실행 하나가 한 스레드에서 돌아 실행별 값이 나온다.

    chat completions(prompt_tokens·completion_tokens)와 Claude 연결(input_tokens·output_tokens) 이름을 모두 읽는다(#983).
    """
    tokens_in = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
    tokens_out = getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
    _used.tokens_in = getattr(_used, "tokens_in", 0) + tokens_in
    _used.tokens_out = getattr(_used, "tokens_out", 0) + tokens_out


def make_llm(model: str, timeout: float | None = None) -> Q.LLM:
    """LLM_PROVIDER의 공급자로 질문 생성 LLM을 만들고 토큰을 센다(#983)."""
    import llm_provider
    from prediction.llm import DEFAULT_TIMEOUT_SECONDS

    return llm_provider.from_env("질문 생성 평가", timeout or DEFAULT_TIMEOUT_SECONDS).json_llm(model, on_call=_count)


@dataclass
class Run:
    survived: int
    cite_ok: float
    number_ok: float
    tokens_in: float = 0.0
    tokens_out: float = 0.0
    questions: list[dict[str, Any]] | None = None


def run_case(case: dict[str, Any], llm: Q.LLM) -> Run:
    """run_prediction의 ⑤⑥(생성 → 다시 쓰기 → 확인)과 같은 순서다. 앞 단계는 고정 입력이 대신한다."""
    context = case["context"]
    citable = {c["cite"]: c["label"] for c in context["citable"]}
    draft = Q.generate_questions(context, llm)
    cite_ok, number_ok = first_draft_rates(draft, citable)
    draft = P.repair_draft(context, draft, citable, llm)
    kept, _ = P.check_questions(draft.questions, citable)
    return Run(survived=len(kept), cite_ok=cite_ok, number_ok=number_ok, questions=kept)


def first_draft_rates(draft: Q.QuestionDraft, citable: dict[str, str]) -> tuple[float, float]:
    """다시 쓰기 전 첫 초안에서 근거 표기·숫자 검사를 통과한 항목 비율. 다시 쓰기가 가려 주기 전의 품질이다."""
    items = [(q.cite, q) for q in draft.questions] + [(s.cite, s) for s in draft.report.sections]
    cite_ok = statistics.mean(bool(c) and all(x in citable for x in c) for c, _ in items) if items else 0.0
    kept, checks = P.check_questions(draft.questions, citable)
    _, blanked, _ = P.check_report(draft.report, citable)
    units = len(items) + 2
    clean = units - checks["droppedQuestions"] - len(checks["blankedTexts"]) - len(blanked)
    return cite_ok, max(clean, 0) / units


Variant = tuple[str, Q.LLM, str | None]


def measure(cases: list[dict[str, Any]], llm: Q.LLM, model: str, runs: int, prompt: str | None = None) -> list[list[Run]]:
    """케이스마다 runs번. prompt가 있으면 시스템 프롬프트를 그것으로 바꿔서 잰다."""
    def job(case: dict[str, Any]) -> Run:
        _used.tokens_in = _used.tokens_out = 0
        try:
            run = run_case(case, llm)
        except Exception:
            run = Run(0, 0.0, 0.0)
        run.tokens_in, run.tokens_out = _used.tokens_in, _used.tokens_out
        return run

    saved = Q.SYSTEM_PROMPT
    if prompt is not None:
        Q.SYSTEM_PROMPT = prompt
    try:
        with ThreadPoolExecutor(8) as pool:
            futures = [[pool.submit(job, case) for _ in range(runs)] for case in cases]
            return [[f.result() for f in row] for row in futures]
    finally:
        Q.SYSTEM_PROMPT = saved


def summarize(per_case: list[list[Run]]) -> dict[str, dict[str, float]]:
    """지표마다 평균과, 같은 입력을 반복한 값의 표준편차(잡음)."""
    out = {}
    for m in METRICS:
        means = [statistics.mean(getattr(r, m) for r in runs) for runs in per_case]
        noise = statistics.mean(statistics.pstdev([getattr(r, m) for r in runs]) for runs in per_case)
        out[m] = {"mean": statistics.mean(means), "noise": noise}
    return out


def verdict(before: dict[str, dict[str, float]], after: dict[str, dict[str, float]], runs: int) -> dict[str, str]:
    """차이가 두 쪽 잡음의 평균 오차(표준오차) 두 배보다 크면 '차이', 아니면 '잡음 범위'."""
    out = {}
    for m in METRICS:
        diff = after[m]["mean"] - before[m]["mean"]
        se = ((before[m]["noise"] ** 2 + after[m]["noise"] ** 2) / runs) ** 0.5
        out[m] = "잡음 범위" if abs(diff) <= 2 * se else ("늘었다" if diff > 0 else "줄었다")
    return out


def table(before: dict, after: dict, runs: int) -> str:
    v = verdict(before, after, runs)
    rows = ["| 지표 | 전 | 후 | 잡음(표준편차) | 판정 |", "|---|---|---|---|---|"]
    for m in METRICS:
        fmt = (lambda x: f"{x:.2f}") if m in ("cite_ok", "number_ok") else (lambda x: f"{x:.1f}")
        rows.append(f"| {m} | {fmt(before[m]['mean'])} | {fmt(after[m]['mean'])} | "
                    f"±{fmt(max(before[m]['noise'], after[m]['noise']))} | {v[m]} |")
    return "\n".join(rows)


JUDGE_PROMPT = """두 예상 질문 묶음(A, B)을 비교한다. 같은 자료로 같은 애널리스트가 쓴 것이다. 어느 쪽이 컨퍼런스콜에서 회사에 던질 질문으로 더 구체적이고 날카롭고 근거에 맞는지 고른다.
출처나 순서로 판단하지 않는다. 비슷하면 tie.
JSON: {"winner": "A" | "B" | "tie", "reason": "한 문장"}"""
JUDGE_SCHEMA = {"type": "object", "properties": {"winner": {"enum": ["A", "B", "tie"]}, "reason": {"type": "string"}},
                "required": ["winner", "reason"]}


def blind_judge(before: list[dict], after: list[dict], llm: Q.LLM, seed: int = 0) -> str:
    """전·후 결과를 순서를 섞어 이름 없이 LLM에 비교시킨다. 'before'·'after'·'tie'."""
    rng = random.Random(seed)
    swap = rng.random() < 0.5
    a, b = (after, before) if swap else (before, after)
    pick = llm([{"role": "system", "content": JUDGE_PROMPT},
                {"role": "user", "content": json.dumps({"A": [q["q"] for q in a], "B": [q["q"] for q in b]}, ensure_ascii=False)}],
               JUDGE_SCHEMA)["winner"]
    if pick == "tie":
        return "tie"
    return "after" if (pick == "A") == swap else "before"


def main(argv: list[str]) -> int:

    from prediction.llm import DEFAULT_MODEL

    args = [a for a in argv if not a.startswith("--")]
    opts = dict(zip(argv, argv[1:]))
    runs = int(args[0]) if args else DEFAULT_RUNS
    cases = load_inputs()
    import llm_provider

    try:
        llm_provider.require_key("질문 생성 평가")
        model = llm_provider.model("PREDICTION_LLM_MODEL", openai_default=DEFAULT_MODEL)
        if model is None:
            raise ValueError("LLM_PROVIDER=anthropic이면 PREDICTION_LLM_MODEL에 모델을 적어야 합니다.")
    except ValueError as e:
        raise SystemExit(str(e)) from None
    llm = make_llm(model)
    after_prompt = Path(opts["--after-prompt"]).read_text(encoding="utf-8") if "--after-prompt" in opts else None

    after_model = opts.get("--after-model", model)
    after_llm = make_llm(after_model) if after_model != model else llm

    print(f"입력 {len(cases)}건 × {runs}회 · 전 {model} / 후 {after_model}{' (프롬프트 교체)' if after_prompt else ''}")
    before = measure(cases, llm, model, runs)
    after = measure(cases, after_llm, after_model, runs, after_prompt)
    print(table(summarize(before), summarize(after), runs))

    if "--judge" in argv:
        wins = [blind_judge(b[0].questions or [], a[0].questions or [], llm, seed=i) for i, (b, a) in enumerate(zip(before, after))]
        print(f"이름 가린 비교(입력마다 첫 실행): 전 {wins.count('before')} · 후 {wins.count('after')} · 비김 {wins.count('tie')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
