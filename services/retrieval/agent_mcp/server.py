from contextlib import AbstractAsyncContextManager
from typing import Callable

from fastapi import FastAPI
from fastmcp import FastMCP
from fastmcp.tools import FunctionTool
from mcp.types import ToolAnnotations

from agent_mcp.http import Guard
from agent_mcp.middleware import RetrievalErrors
from agent_mcp.tools import TOOLS
from agent_mcp.tools.news_live import search_news_live

INSTRUCTIONS = """대상 회사(데이터 판의 회사 표, 지금은 통신 3사 SKT·KT·LG유플러스와 SK브로드밴드)의 DART 공시 숫자,
공용 문서(IR 자료·공시 원문)와 원문 표, 올린 자료의 준비 결과를 읽는 도구입니다.
기준 시점·데이터 판·허용 문서는 연결 헤더로 정해져 있어 도구 인자로 바꿀 수 없습니다.
조회 도구(get_filing_table·query_financials 등)의 숫자는 원 단위 원본값입니다.
build_chart는 계산을 끝낸 차트 값이라 원 단위가 아닙니다. 응답의 unit·unit_label(금액)과 계열 format(amount·percent)을 따르세요.
search_news_live만 판 밖(네이버 뉴스)을 찾습니다. 기준 시점은 같은 연결 헤더로 걸러집니다.
근거로 쓸 때는 결과의 cite(차트는 점의 cites)를 그대로 옮겨 적으세요."""

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)
# 판 밖(외부 서비스)을 찾는 도구. 저장하지 않으므로 읽기 전용이다
OPEN_WORLD = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=True)
OPEN_WORLD_TOOLS = {search_news_live}


def create_server() -> FastMCP:
    server = FastMCP(
        "telescope-retrieval",
        instructions=INSTRUCTIONS,
        middleware=[RetrievalErrors()],
        mask_error_details=True,
    )
    for t in TOOLS:
        server.add_tool(FunctionTool.from_function(t, annotations=OPEN_WORLD if t in OPEN_WORLD_TOOLS else READ_ONLY))
    return server


def mount(
    app: FastAPI, server: FastMCP
) -> Callable[[FastAPI], AbstractAsyncContextManager]:
    """/mcp에 붙이고, 앱 lifespan 안에서 열어야 하는 MCP lifespan을 돌려준다."""
    http = server.http_app(path="/", stateless_http=True, json_response=True)
    app.mount("/mcp", Guard(http))
    return http.lifespan
