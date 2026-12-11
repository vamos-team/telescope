package com.telescope.research.infra.python;

import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyInfo;

import java.util.List;

/**
 * 에이전트 요청에 싣는 회사 한 곳(#917, {@code docs/backend/ai-contract.md} 2.14). 에이전트가 하드코딩한 회사 표 대신 이 목록으로
 * 고유번호·이름을 맞추고, 업종 이름을 프롬프트에 넣는다. 꺼진 회사도 싣는다(지난 판·문서의 회사 이름이 계속 맞아야 한다).
 *
 * @param corpCode     DART 고유번호
 * @param shortName    회사 키(예: SKT)
 * @param name         정식 이름
 * @param stockCode    종목코드. 비상장이면 null
 * @param industry     업종 코드(예: TELECOM)
 * @param industryName 업종 이름(예: 통신)
 * @param enabled      적재·화면 대상인지
 */
public record AgentCompany(String corpCode, String shortName, String name, String stockCode, String industry,
                           String industryName, boolean enabled) {

    /** 회사 값을 요청 칸으로 바꾼다. */
    public static AgentCompany from(CompanyInfo c) {
        return new AgentCompany(c.corpCode(), c.shortName(), c.name(), c.stockCode(), c.industry().name(),
                c.industry().label(), c.enabled());
    }

    /** 회사 표 전체(꺼진 회사 포함, 목록 순서)를 요청 칸으로 바꾼다. */
    public static List<AgentCompany> of(CompanyCatalog catalog) {
        return catalog.all().stream().map(AgentCompany::from).toList();
    }
}
