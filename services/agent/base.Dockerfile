# 무거운 추론 의존성(torch·sentence-transformers 등)과 고정 커밋의 모델만 담는 base 이미지.
# requirements.txt·models.env(모델 버전)·이 파일·prediction/model_pins.py가 바뀔 때만 재빌드되고,
# agent 이미지는 이걸 FROM 해서 코드만 얹는다.
# 모델을 이미지에 넣어 두어 pod가 시작할 때 Hugging Face에서 받지 않는다(저장소 공개, 토큰 불필요).
# 빌드 컨텍스트는 저장소 루트.
FROM python:3.12-slim
WORKDIR /app
COPY services/agent/requirements.txt services/agent/requirements.txt
RUN pip install --no-cache-dir -r services/agent/requirements.txt
ENV HF_HOME=/opt/hf
COPY services/agent/models.env services/agent/models.env
COPY services/agent/prediction/model_pins.py services/agent/prediction/model_pins.py
RUN python services/agent/prediction/model_pins.py
