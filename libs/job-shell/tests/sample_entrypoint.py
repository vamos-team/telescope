"""실제 모드 테스트용 ai 등록 함수. 자료 준비만 구현한 상태(분석·예측 미구현)를 흉내 낸다."""

from pathlib import Path

from job_shell.jobs.models import JobType

# 파이프라인이 받은 payload를 테스트가 확인할 수 있게 남긴다
CALLS: list[dict] = []


def prepare(ctx, payload):
    """받은 file_path의 내용을 읽어 돌려준다. 실행 중에 파일이 실제로 있는지 확인하는 용도."""
    path = Path(payload["file_path"])
    CALLS.append({**payload, "existed": path.exists(), "suffix": path.suffix})
    return {"summary": path.read_text(encoding="utf-8"), "figures": [], "tags": []}


def register(registry):
    """자료 준비만 붙인다."""
    registry.register(JobType.DOCUMENT_PREPARATION, prepare)


# 검토·질문 생성이 돌려줄 값. 테스트가 정한다
RESULTS: dict = {}


def review(ctx, payload):
    """테스트가 정한 검토 결과를 그대로 돌려준다."""
    return RESULTS["analysis"]


def generate_questions(ctx, payload):
    """테스트가 정한 질문 생성 결과를 그대로 돌려준다."""
    return RESULTS["prediction"]


def register_all(registry):
    """자료 준비·검토·질문 생성을 모두 붙인다."""
    register(registry)
    registry.register(JobType.ANALYSIS, review)
    registry.register(JobType.PREDICTION, generate_questions)


NOT_CALLABLE = "등록 함수가 아님"
