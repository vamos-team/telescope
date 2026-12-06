# 무거운 의존성(langgraph·fastmcp 등)만 담는 base 이미지.
# requirements.txt·이 파일이 바뀔 때만 재빌드되고, agent 이미지는 이걸 FROM 해서 코드만 얹는다.
# 모델 추론은 services/model-server가 맡아 이 이미지에는 모델이 없다.
# 빌드 컨텍스트는 저장소 루트.
FROM python:3.12-slim
WORKDIR /app
COPY services/agent/requirements.txt services/agent/requirements.txt
RUN pip install --no-cache-dir -r services/agent/requirements.txt
