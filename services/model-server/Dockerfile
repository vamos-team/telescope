# 무거운 의존성과 모델은 base 이미지(base.Dockerfile)에 있고, 여기선 코드만 얹는다.
# MODEL_SERVER_BASE는 CI/CD가 GHCR의 base 태그로 넘긴다.
# 로컬: docker build -f services/model-server/base.Dockerfile -t telescope-model-server-base:local . 를 먼저 한 뒤 빌드.
# 빌드 컨텍스트는 저장소 루트.
ARG MODEL_SERVER_BASE=telescope-model-server-base:local
FROM ${MODEL_SERVER_BASE}
WORKDIR /app/services/model-server
COPY services/model-server/*.py ./
ENV PYTHONPATH=/app/services/model-server
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
