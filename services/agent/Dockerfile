# 빌드 컨텍스트는 저장소 루트: docker build -f services/agent/Dockerfile .
# 의존성(torch·sentence-transformers 등)을 코드보다 먼저 설치해, 코드만 바뀌면 이 층을 다시 쓴다.
FROM python:3.12-slim
WORKDIR /app
COPY services/agent/requirements.txt services/agent/requirements.txt
RUN pip install --no-cache-dir -r services/agent/requirements.txt
COPY libs/job-shell/ libs/job-shell/
RUN pip install --no-cache-dir ./libs/job-shell
COPY services/agent/ services/agent/
# 등록 함수(PIPELINE_ENTRYPOINT=prediction.register:register)가 prediction 패키지를 찾는 위치
ENV PYTHONPATH=/app/services/agent
CMD ["uvicorn", "job_shell.main:app", "--host", "0.0.0.0", "--port", "8000"]
