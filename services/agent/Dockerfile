# 무거운 의존성과 모델은 base 이미지(base.Dockerfile)에 있고, 여기선 job-shell과 코드만 얹는다.
# AGENT_BASE는 CI/CD가 GHCR의 base 태그로 넘긴다.
# 로컬: docker build -f services/agent/base.Dockerfile -t telescope-agent-base:local . 를 먼저 한 뒤 빌드.
# 빌드 컨텍스트는 저장소 루트.
ARG AGENT_BASE=telescope-agent-base:local
FROM ${AGENT_BASE}
WORKDIR /app
COPY libs/job-shell/ libs/job-shell/
RUN pip install --no-cache-dir ./libs/job-shell
COPY services/agent/ services/agent/
# 등록 함수(PIPELINE_ENTRYPOINT=prediction.register:register)가 prediction 패키지를 찾는 위치
ENV PYTHONPATH=/app/services/agent
CMD ["uvicorn", "job_shell.main:app", "--host", "0.0.0.0", "--port", "8000"]
