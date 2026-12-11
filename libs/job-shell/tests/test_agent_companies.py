"""에이전트 요청의 회사 목록(#917, ai-contract 2.14). 있으면 payload에 싣고 애널리스트 대상 회사를 그 목록으로 확인한다.
없으면(예전 research) payload 모양과 애널리스트 대상(통신 3사)이 예전과 같다."""

import pytest

from conftest import HEADERS, wait_for
from test_analyst_view_job import BODY as VIEW_BODY, OK
from test_analyst_insight_job import BODY as INSIGHT_BODY

JOBS = "/internal/v1/jobs"


def company(short, corp, stock, enabled=True):
    return {"corpCode": corp, "shortName": short, "name": short, "stockCode": stock, "industry": "TELECOM",
            "industryName": "통신", "enabled": enabled}


COMPANIES = [company("SKT", "00159023", "017670"), company("KT", "00190321", "030200", enabled=False),
             company("SKB", "00243988", None), company("삼성전자", "00126380", "005930")]


def _run(make_client, path, body):
    seen = {}

    def pipeline(ctx, payload):
        seen["payload"] = payload
        return OK

    client = make_client(pipeline)
    res = client.post(f"{JOBS}/{path}", json=body, headers=HEADERS)
    if res.status_code == 202:
        wait_for(client, res.json()["jobId"], {"SUCCEEDED", "FAILED"})
    return res, seen


def test_payload_carries_companies_only_when_sent(make_client):
    _, seen = _run(make_client, "analyst-view", VIEW_BODY)
    assert "companies" not in seen["payload"]                    # 예전 research: payload 모양 그대로
    _, seen = _run(make_client, "analyst-view", {**VIEW_BODY, "analystViewRunId": "8", "companies": COMPANIES})
    got = seen["payload"]["companies"]
    assert [c["short_name"] for c in got] == ["SKT", "KT", "SKB", "삼성전자"]
    assert got[0] == {"corp_code": "00159023", "short_name": "SKT", "name": "SKT", "stock_code": "017670",
                      "industry": "TELECOM", "industry_name": "통신", "enabled": True}


@pytest.mark.parametrize("path,body", [("analyst-view", VIEW_BODY), ("analyst-insight", INSIGHT_BODY)])
def test_analyst_company_follows_enabled_listed_companies_in_the_list(make_client, path, body):
    with_list = {**body, "companies": COMPANIES}
    assert _run(make_client, path, {**with_list, "company": "삼성전자"})[0].status_code == 202
    for bad in ("KT", "SKB", "LGU+"):                             # 꺼짐, 비상장, 목록에 없음
        assert _run(make_client, path, {**with_list, "company": bad})[0].status_code == 422
    # 목록이 없으면 예전처럼 통신 3사만
    assert _run(make_client, path, {**body, "company": "LGU+"})[0].status_code == 202
    assert _run(make_client, path, {**body, "company": "삼성전자"})[0].status_code == 422


@pytest.mark.parametrize("bad", [{"corpCode": "123"}, {"stockCode": "12"}, {"industryName": ""}])
def test_bad_company_entries_are_rejected(make_client, bad):
    body = {**VIEW_BODY, "companies": [{**COMPANIES[0], **bad}]}
    assert _run(make_client, "analyst-view", body)[0].status_code == 422
