"""공통 시각화 스펙 ChartSpec v1(docs/ai/visualization.md). 화면과 agent가 같은 모양을 받는다.

값은 코드가 계산·단위 환산을 끝낸 숫자다. 표시 형식(소수 자릿수, 천 단위 쉼표)만 그리는 쪽이 정한다.
필드는 입구 규칙을 따른다: MCP 도구는 snake_case 그대로, 화면 HTTP는 camelCase로 바꿔 준다(api-spec 1장).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints, model_validator

PresetKind = Literal[
    "kpis", "perf_combo", "margin_lines", "growth_rev_op",
    "stab_ratios", "bs_le", "cf_act", "capex_combo", "peer_opm", "yoy_heat",
]
ChartType = Literal["kpis", "bars", "lines", "combo", "hbars"]  # hbars: 마지막 기간 하나, 계열 하나가 막대 하나(순서 = 순위)
# 회사 짧은 이름. 형식만 보고, 어느 회사를 받는지는 판의 대상 회사 표로 판을 연 뒤 정한다(#912, 상장사만)
Company = Annotated[str, StringConstraints(min_length=1, max_length=20)]
Period = Literal["y", "q"]                 # 연간 · 분기(3개월 값)
Unit = Literal["eok", "bil", "tril"]       # 억원 · 십억원 · 조원
Basis = Literal["consolidated", "separate"]
Format = Literal["amount", "percent"]      # amount: unit 단위 금액, percent: % 값(부채비율 150 = 150%)


class Point(BaseModel):
    value: float | None                     # 없으면 null. 0으로 채우지 않는다
    cites: list[str]                        # 공시 표 셀 근거. 계산 값은 입력 값들의 cite
    published_date: str | None              # 근거 공시 중 가장 늦은 접수일(yyyy-MM-dd)
    cites_complete: bool = True             # 값을 만든 입력마다 cite가 있다. false면 cites는 일부 입력의 것뿐(주석 값 등)


class Series(BaseModel):
    name: str
    company: str
    format: Format
    mark: Literal["bar", "line"]
    axis: Literal["left", "right"] = "left"
    highlight: bool = False                 # 동종사 차트에서 선택한 회사
    points: list[Point]


class ReferenceLine(BaseModel):
    value: float
    label: str
    axis: Literal["left", "right"] = "left"


class ChartSpec(BaseModel):
    spec_version: Literal[1] = 1
    kind: PresetKind
    chart_type: ChartType
    title: str
    subtitle: str
    companies: list[str]
    basis: Basis
    period: Period
    unit: Unit
    unit_label: str
    as_of_date: str | None
    data_version_id: int
    labels: list[str]                       # 가로축 기간: 연간 '2025', 분기 '2025Q3'
    series: list[Series]
    reference_lines: list[ReferenceLine] = []
    missing_count: int                      # 값이 null인 점의 수

    @model_validator(mode="after")
    def _shape(self) -> ChartSpec:
        for s in self.series:
            if len(s.points) != len(self.labels):
                raise ValueError(f"계열 '{s.name}'의 점 수({len(s.points)})가 기간 수({len(self.labels)})와 다릅니다.")
        if self.chart_type != "combo" and any(x.axis == "right" for x in [*self.series, *self.reference_lines]):
            raise ValueError("오른쪽 축(계열·기준선)은 combo 차트에서만 씁니다.")
        if self.chart_type == "hbars" and len(self.labels) > 1:
            raise ValueError("hbars는 기간 하나만 그립니다.")
        if self.missing_count != sum(p.value is None for s in self.series for p in s.points):
            raise ValueError("missing_count가 null 점 수와 다릅니다.")
        return self


SCHEMA_PATH = Path(__file__).with_name("chart_spec.schema.json")


def schema_text() -> str:
    """MCP 응답(snake_case) 기준 JSON Schema. 화면 HTTP는 같은 구조의 camelCase다."""
    return json.dumps(ChartSpec.model_json_schema(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":  # python -m viz.spec → chart_spec.schema.json 다시 만들기
    SCHEMA_PATH.write_text(schema_text(), encoding="utf-8")
