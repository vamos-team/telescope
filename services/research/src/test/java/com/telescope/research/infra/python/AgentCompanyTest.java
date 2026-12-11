package com.telescope.research.infra.python;

import com.telescope.research.company.TestCompanies;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyInfo;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/** 에이전트 요청의 회사 목록(#917, ai-contract 2.14): 회사 표 전체(꺼진 회사 포함)를 순서대로, 업종 코드·이름과 함께 싣는다. */
class AgentCompanyTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();

    @Test
    void 회사_표_전체를_업종과_함께_싣는다() {
        List<CompanyInfo> all = new ArrayList<>(TestCompanies.SEED);
        all.add(new CompanyInfo("00000001", "OFF", "꺼진회사", null, List.of(), false));
        List<AgentCompany> got = AgentCompany.of(CompanyCatalog.of(all));

        assertThat(got).extracting(AgentCompany::shortName).containsExactly("SKT", "KT", "LGU+", "SKB", "OFF");
        assertThat(got.get(0)).isEqualTo(new AgentCompany("00159023", "SKT", "SK텔레콤", "017670", "TELECOM", "통신", true));
        assertThat(got.get(4).enabled()).isFalse();
    }

    @Test
    void 요청_JSON에_companies가_실리고_예전_생성자는_null이다() {
        List<AgentCompany> companies = AgentCompany.of(TestCompanies.seed());
        AnalystInsightRequest with = new AnalystInsightRequest("1", LocalDate.of(2025, 12, 31), "SKT", 2025,
                new DataVersionRef(3L, "duckdb/x.duckdb", null), List.of(), companies);
        JsonNode body = JSON.valueToTree(with);
        assertThat(body.get("companies").get(3).get("shortName").asString()).isEqualTo("SKB");
        assertThat(body.get("companies").get(3).get("stockCode").isNull()).isTrue();
        assertThat(body.get("companies").get(0).get("industryName").asString()).isEqualTo("통신");

        AnalystInsightRequest old = new AnalystInsightRequest("1", LocalDate.of(2025, 12, 31), "SKT", 2025,
                new DataVersionRef(3L, "duckdb/x.duckdb", null), List.of());
        assertThat(old.companies()).isNull();
    }
}
