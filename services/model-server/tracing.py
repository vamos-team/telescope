"""요청 추적과 로그 전송. OTEL_EXPORTER_OTLP_ENDPOINT(추적), OTEL_EXPORTER_OTLP_LOGS_ENDPOINT(로그)가 있을 때만 켠다."""
import logging
import os

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# 상태 확인과 지표 수집은 남기지 않는다
EXCLUDED_URLS = "://[^/]+/(health|metrics)$"


def install_tracing(app: FastAPI) -> None:
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        provider = TracerProvider()
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app, excluded_urls=EXCLUDED_URLS, exclude_spans=["receive", "send"])
        HTTPXClientInstrumentor().instrument()
    if os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"):
        _export_logs()


def _export_logs() -> None:
    # 콘솔 출력을 먼저 만든다. 루트에 핸들러가 생긴 뒤의 basicConfig는 아무 일도 하지 않는다
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    provider = LoggerProvider()
    provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    handler = LoggingHandler(level=logging.INFO, logger_provider=provider)
    # uvicorn 로거는 루트로 올리지 않아 처리하지 못한 예외를 받으려면 따로 붙인다
    for name in (None, "uvicorn"):
        logging.getLogger(name).addHandler(handler)
