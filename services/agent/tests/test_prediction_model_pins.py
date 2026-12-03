"""모델 버전 파일(models.env) 읽기. 내려받기는 test_prediction_jupeter.py가 실제로 확인한다."""

import pytest

from prediction.model_pins import PINS_FILE, ModelPins, read_file

GOOD = """# 주석은 건너뛴다
PREDICTION_MODEL_REPO=org/model
PREDICTION_MODEL_REVISION=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

PREDICTION_EMBED_MODEL=org/embed
PREDICTION_EMBED_REVISION=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
"""


def test_repository_file_is_valid():
    assert read_file(PINS_FILE).repo == "skala3-telescope/Jupeter-v1.1"


def test_reads_all_four_values(tmp_path):
    path = tmp_path / "models.env"
    path.write_text(GOOD, encoding="utf-8")
    assert read_file(path) == ModelPins("org/model", "a" * 40, "org/embed", "b" * 40)


def test_missing_value_fails(tmp_path):
    path = tmp_path / "models.env"
    path.write_text(GOOD.replace("PREDICTION_EMBED_MODEL=org/embed", "PREDICTION_EMBED_MODEL="), encoding="utf-8")
    with pytest.raises(ValueError, match="PREDICTION_EMBED_MODEL"):
        read_file(path)


def test_branch_name_is_not_a_pin(tmp_path):
    path = tmp_path / "models.env"
    path.write_text(GOOD.replace("a" * 40, "main"), encoding="utf-8")
    with pytest.raises(ValueError, match="커밋 해시"):
        read_file(path)
