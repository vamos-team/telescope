"""업로드 자료 준비(#786). job-shell 등록 함수는 `register`다(`PIPELINE_ENTRYPOINT=preparation:register`)."""
from preparation.pipeline import prepare, register

__all__ = ["prepare", "register"]
