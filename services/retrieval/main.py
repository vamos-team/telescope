"""retrieval: 읽기 전용 조회 서비스. 두 입구가 같은 조회 코드(stores/)를 쓴다.

    /internal/v1/...  화면용 HTTP (screen/). 범위는 요청 본문
    /mcp              agent용 MCP (agent_mcp/). 범위는 X-Scope-* 헤더
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from agent_mcp import create_server, mount
from config import Settings
from errors import RetrievalError
from http_metrics import install_metrics
from screen import router as screen_router
from stores.chroma.documents import DocumentStore
from stores.duckdb.version import DataVersionStore
from stores.embedder import QueryEmbedder
from stores.files.prepared import PreparedStore
from stores.ingest import IngestClient
from tracing import install_tracing


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        resolved = settings or Settings()
        versions = DataVersionStore(resolved)
        async with mcp_lifespan(app):
            yield {
                "settings": resolved,
                "versions": versions,
                "documents": DocumentStore(resolved),
                "embedder": QueryEmbedder(resolved.model_server_url, resolved.model_server_timeout_seconds),
                "prepared": PreparedStore(resolved),
                "ingest": IngestClient(resolved.ingest_service_base_url, resolved.internal_api_key,
                                       resolved.ingest_timeout_seconds),
            }
        versions.close()

    app = FastAPI(lifespan=lifespan)
    app.include_router(screen_router)
    install_metrics(app)
    install_tracing(app)
    mcp_lifespan = mount(app, create_server())

    @app.exception_handler(RetrievalError)
    async def retrieval_error(_, exc: RetrievalError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.body())

    @app.get("/health")
    async def health() -> dict[str, str]:
        """살아 있는지 확인. async라 조회가 밀려 스레드가 모두 차도 답한다(#426)."""
        return {"status": "ok"}

    return app


app = create_app()
