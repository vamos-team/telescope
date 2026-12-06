"""예측모델·문장 임베더의 버전 읽기와 내려받기. 버전 값은 `services/model-server/models.env`에만 둔다.

model-server base 이미지(`services/model-server/base.Dockerfile`)가 이 파일과 models.env만 복사해 실행해서 모델을 이미지에 미리 받아 둔다.
그래서 이 파일은 표준 라이브러리 밖의 모듈을 맨 위에서 import하지 않는다.
"""

import re
from dataclasses import dataclass
from pathlib import Path

PINS_FILE = Path(__file__).resolve().parent / "models.env"
CHECKPOINT_FILE = "best_jupeter_v1.pt"
MODEL_PATTERNS = ["jupeter_v1/*", CHECKPOINT_FILE]
_FIELDS = {
    "repo": "PREDICTION_MODEL_REPO",
    "revision": "PREDICTION_MODEL_REVISION",
    "embed_model": "PREDICTION_EMBED_MODEL",
    "embed_revision": "PREDICTION_EMBED_REVISION",
}
_COMMIT = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class ModelPins:
    repo: str
    revision: str
    embed_model: str
    embed_revision: str


def read_file(path: Path = PINS_FILE) -> ModelPins:
    """models.env의 값. 네 값이 모두 있어야 하고 커밋은 40자리 해시여야 한다(브랜치 이름이면 받을 때마다 바뀔 수 있다)."""
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    missing = [env for env in _FIELDS.values() if not values.get(env)]
    if missing:
        raise ValueError(f"{path}에 값이 없습니다: {', '.join(missing)}")
    pins = ModelPins(**{field: values[env] for field, env in _FIELDS.items()})
    for env, commit in (("PREDICTION_MODEL_REVISION", pins.revision), ("PREDICTION_EMBED_REVISION", pins.embed_revision)):
        if not _COMMIT.fullmatch(commit):
            raise ValueError(f"{path}의 {env}는 40자리 커밋 해시여야 합니다")
    return pins


def download(pins: ModelPins) -> tuple[str, str]:
    """(모델 코드·가중치 경로, 임베더 경로). 캐시(HF_HOME)에 있으면 받지 않는다."""
    from huggingface_hub import snapshot_download

    root = snapshot_download(pins.repo, revision=pins.revision, allow_patterns=MODEL_PATTERNS)
    embed_path = snapshot_download(pins.embed_model, revision=pins.embed_revision)
    return root, embed_path


if __name__ == "__main__":
    print(*download(read_file()), sep="\n")
