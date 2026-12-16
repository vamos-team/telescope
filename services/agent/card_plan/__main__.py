"""로컬 실행: 실제 retrieval·LLM으로 문장 하나의 배치안 JSON을 출력한다(설계 10장).

    python -m card_plan "SKT 해킹 사태로 영업이익 감소" --as-of 2025-09-30 \
        --duckdb-path duckdb/finance-7.duckdb --data-version-id 7 [--embed 모델@커밋] [--allowed-documents allowed.json] \
        [--news-live]

환경 변수는 검토와 같다: RETRIEVAL_SERVICE_BASE_URL, INTERNAL_API_KEY, LLM_PROVIDER와 그 키(OPENAI_API_KEY 또는 ANTHROPIC_API_KEY),
(문서 검색 시) 모델 서버 주소.
allowed.json은 [{"document_id", "document_version_id", "doc_version", "company", "published_date"}] 목록이다.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from types import MappingProxyType

from job_shell.jobs.pipeline import DataVersionScope, JobContext

from analysis.retrieval import RetrievalClient, document_search
from card_plan.pipeline import ACCOUNTS, make_card_plan_pipeline
from card_plan.register import card_plan_model


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m card_plan")
    ap.add_argument("prompt")
    ap.add_argument("--as-of", required=True, type=date.fromisoformat)
    ap.add_argument("--duckdb-path")
    ap.add_argument("--data-version-id", type=int)
    ap.add_argument("--embed")
    ap.add_argument("--allowed-documents")
    ap.add_argument("--news-live", action="store_true", help="네이버 뉴스 검색 도구(search_news_live)를 준다(#765)")
    a = ap.parse_args(argv)

    docs = json.load(open(a.allowed_documents, encoding="utf-8")) if a.allowed_documents else []
    version = (DataVersionScope(id=a.data_version_id, duckdb_path=a.duckdb_path, embed=a.embed)
               if a.data_version_id is not None and a.duckdb_path else None)
    keys = {str(d["document_version_id"]): d["doc_version"] for d in docs if d.get("doc_version")}
    ctx = JobContext(job_id="local-card-plan", as_of_date=a.as_of,
                     allowed_document_version_ids=frozenset(str(d["document_version_id"]) for d in docs),
                     data_version=version, allowed_document_keys=MappingProxyType(keys))
    import llm_provider

    client = RetrievalClient.from_env()
    search = None
    if a.embed:
        from prediction.embed import QueryEmbedder
        from prediction.model_client import ModelServerClient

        search = document_search(client, QueryEmbedder(ModelServerClient.from_env()))
    provider, model = llm_provider.from_env("카드 구성", 45.0), card_plan_model()
    if model is None:
        raise SystemExit("LLM_PROVIDER=anthropic이면 CARD_PLAN_LLM_MODEL에 모델을 적어야 합니다.")
    fn = make_card_plan_pipeline(provider.json_llm(model), provider.tool_llm(model), client, ACCOUNTS,
                                 search, a.news_live)
    out = fn(ctx, {"prompt": a.prompt, "allowed_documents": docs, "canvas": None})
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
