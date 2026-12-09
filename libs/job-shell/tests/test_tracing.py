import logging

from fastapi.testclient import TestClient
from opentelemetry import trace

from conftest import ANALYSIS_BODY, HEADERS, make_settings, registry_with, wait_for
from job_shell.main import create_app
from job_shell.metrics import CURRENT_JOB_TYPE

TRACE_ID = 0x1234567890ABCDEF1234567890ABCDEF


def test_job_keeps_the_trace_and_type_of_the_start_request(db_path):
    seen = {}

    def pipeline(ctx, payload):
        seen["pipeline"] = trace.get_current_span().get_span_context().trace_id
        seen["job_type"] = CURRENT_JOB_TYPE.get()
        raise RuntimeError("실패")

    class Recorder(logging.Handler):
        def emit(self, record):
            if "파이프라인 예외" in record.getMessage():
                seen["failure_log"] = trace.get_current_span().get_span_context().trace_id

    app = create_app(make_settings(db_path), registry_with(pipeline))

    @app.middleware("http")
    async def traced_request(request, call_next):
        parent = trace.SpanContext(TRACE_ID, 1, is_remote=True, trace_flags=trace.TraceFlags(1))
        with trace.use_span(trace.NonRecordingSpan(parent)):
            return await call_next(request)

    recorder = Recorder()
    logger = logging.getLogger("job_shell.jobs.worker")
    logger.addHandler(recorder)
    try:
        with TestClient(app) as client:
            res = client.post("/internal/v1/jobs/analysis", json=ANALYSIS_BODY, headers=HEADERS)
            wait_for(client, res.json()["jobId"], {"FAILED"})
    finally:
        logger.removeHandler(recorder)

    assert seen == {"pipeline": TRACE_ID, "job_type": "analysis", "failure_log": TRACE_ID}
