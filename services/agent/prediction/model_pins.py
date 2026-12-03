"""예측모델·문장 임베더의 고정 커밋과 내려받기.

agent base 이미지(`services/agent/base.Dockerfile`)가 이 파일만 복사해 실행해서 모델을 이미지에 미리 받아 둔다.
그래서 이 파일은 표준 라이브러리 밖의 모듈을 맨 위에서 import하지 않는다. 커밋을 바꾸면 base 이미지도 다시 만들어진다.
"""

DEFAULT_MODEL_REPO = "skala3-telescope/Jupeter-v1.1"
DEFAULT_MODEL_REVISION = "7d0b3fa1f550b147b6102a10a30c0a605090aa94"
DEFAULT_EMBED_MODEL = "skala3-telescope/kf_deberta_ft-finale"
DEFAULT_EMBED_REVISION = "7dbdb04d3160a185b40ddcce1ccffb9bb328d7aa"
CHECKPOINT_FILE = "best_jupeter_v1.pt"
MODEL_PATTERNS = ["jupeter_v1/*", CHECKPOINT_FILE]


def download(repo: str = DEFAULT_MODEL_REPO, revision: str = DEFAULT_MODEL_REVISION,
             embed_model: str = DEFAULT_EMBED_MODEL, embed_revision: str = DEFAULT_EMBED_REVISION) -> tuple[str, str]:
    """(모델 코드·가중치 경로, 임베더 경로). 캐시(HF_HOME)에 있으면 받지 않는다."""
    from huggingface_hub import snapshot_download

    root = snapshot_download(repo, revision=revision, allow_patterns=MODEL_PATTERNS)
    embed_path = snapshot_download(embed_model, revision=embed_revision)
    return root, embed_path


if __name__ == "__main__":
    print(*download(), sep="\n")
