package com.telescope.research.company.service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;

/**
 * research가 쓰는 회사 목록을 한 곳에서 돌려준다(#899, {@code docs/backend/company-master.md}). 원본은 회사 표다.
 *
 * <p>목록은 쓰임에 따라 셋으로 나눈다.
 * <ul>
 *   <li>켜진 회사 전체({@link #enabled}): 적재 대상, 업로드, 뉴스, 화면 목록</li>
 *   <li>켜진 상장사({@link #listedShortNames}): 예측모델·대시보드·요약 차트처럼 종목코드가 필요한 기능</li>
 *   <li>이름 대응({@link #namesByCorpCode}·{@link #corpCodesByName}): 꺼진 회사도 포함한다. 지난 판·문서의 회사가
 *       계속 이름으로 바뀌어야 하기 때문이다</li>
 * </ul>
 * 모든 목록은 회사 표의 순서({@code display_order})를 따른다.
 */
public interface CompanyCatalog {

    /** 모든 회사(꺼진 회사 포함)를 목록 순서대로. */
    List<CompanyInfo> all();

    /** 정해진 목록으로 만든다. 테스트가 DB 없이 같은 회사 목록을 쓸 때 쓴다. */
    static CompanyCatalog of(List<CompanyInfo> companies) {
        List<CompanyInfo> copy = List.copyOf(companies);
        return () -> copy;
    }

    /**
     * 회사별 IR 링크(#914): DART 고유번호 → 분기 순서의 링크. 적재 요청의 {@code irLinks}가 된다. 기본은 없음(링크 표를 읽지
     * 않는 테스트용 목록).
     */
    default Map<String, List<IrLinkInfo>> irLinksByCorpCode() {
        return Map.of();
    }

    /** 켜진 회사를 목록 순서대로. */
    default List<CompanyInfo> enabled() {
        return all().stream().filter(CompanyInfo::enabled).toList();
    }

    /** 켜진 회사의 짧은 이름. */
    default List<String> enabledShortNames() {
        return enabled().stream().map(CompanyInfo::shortName).toList();
    }

    /** 켜진 상장사(종목코드 있음)의 짧은 이름. */
    default List<String> listedShortNames() {
        return enabled().stream().filter(CompanyInfo::listed).map(CompanyInfo::shortName).toList();
    }

    /** 상장사(종목코드 있음)의 짧은 이름. 꺼진 회사도 포함한다. 지난 판으로 그리는 분석 차트가 쓴다(#922). */
    default List<String> allListedShortNames() {
        return all().stream().filter(CompanyInfo::listed).map(CompanyInfo::shortName).toList();
    }

    /** 켜진 회사의 DART 고유번호. 적재 대상이다. */
    default List<String> enabledCorpCodes() {
        return enabled().stream().map(CompanyInfo::corpCode).toList();
    }

    /** DART 고유번호 → 짧은 이름. 꺼진 회사도 포함한다. */
    default Map<String, String> namesByCorpCode() {
        Map<String, String> out = new LinkedHashMap<>();
        all().forEach(c -> out.put(c.corpCode(), c.shortName()));
        return out;
    }

    /** 짧은 이름 → DART 고유번호. 꺼진 회사도 포함한다. */
    default Map<String, String> corpCodesByName() {
        Map<String, String> out = new LinkedHashMap<>();
        all().forEach(c -> out.put(c.shortName(), c.corpCode()));
        return out;
    }

    /**
     * 검색어에서 회사를 찾는 대응: 소문자 낱말 → 짧은 이름. 켜진 회사의 짧은 이름 자신과 별칭을 담는다(#799).
     * 공용 문서·뉴스 목록 검색과 실시간 뉴스 검색이 같은 규칙을 쓴다.
     */
    default Map<String, String> aliasToName() {
        Map<String, String> out = new LinkedHashMap<>();
        for (CompanyInfo c : enabled()) {
            out.put(c.shortName().toLowerCase(Locale.ROOT), c.shortName());
        }
        for (CompanyInfo c : enabled()) {
            for (String alias : c.aliases()) {
                if (alias != null && !alias.isBlank()) {
                    out.put(alias.strip().toLowerCase(Locale.ROOT), c.shortName());
                }
            }
        }
        return Map.copyOf(out);
    }

    /** 고른 회사를 켜진 회사의 짧은 이름 표기로 돌려준다. 대소문자와 앞뒤 공백은 무시한다. 없으면 비어 있다. */
    default Optional<String> enabledShortName(String selected) {
        if (selected == null) {
            return Optional.empty();
        }
        String wanted = selected.strip();
        return enabledShortNames().stream().filter(n -> n.equalsIgnoreCase(wanted)).findFirst();
    }
}
