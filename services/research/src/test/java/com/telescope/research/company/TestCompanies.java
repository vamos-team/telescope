package com.telescope.research.company;

import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyInfo;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 테스트용 회사 목록(#899). DB 없이 서비스가 회사 표와 같은 목록을 쓰게 한다. */
public final class TestCompanies {

    /** 마이그레이션(V43·V44)이 넣는 4곳과 같은 목록(같은 순서). */
    public static final List<CompanyInfo> SEED = List.of(
            new CompanyInfo("00159023", "SKT", "SK텔레콤", "017670", List.of("sk텔레콤"), List.of("SK텔레콤"), true),
            new CompanyInfo("00190321", "KT", "KT", "030200", List.of("케이티"), List.of("KT"), true),
            new CompanyInfo("00231363", "LGU+", "LG유플러스", "032640", List.of("lgu", "lg유플러스", "유플러스"),
                    List.of("LG유플러스"), true),
            new CompanyInfo("00243988", "SKB", "SK브로드밴드", null, List.of("sk브로드밴드"), List.of("SK브로드밴드"), true));

    private TestCompanies() {
    }

    /** DB 없는 Spring 테스트(웹 계층 등)에 시드와 같은 회사 목록을 빈으로 넣는다. */
    @TestConfiguration
    public static class Config {

        @Bean
        CompanyCatalog companyCatalog() {
            return seed();
        }
    }

    /** 마이그레이션과 같은 4곳. */
    public static CompanyCatalog seed() {
        return CompanyCatalog.of(SEED);
    }

    /**
     * 고유번호 → 짧은 이름과 별칭으로 만든다. 예전 설정(company-names·company-aliases)으로 쓰던 테스트를 같은 뜻으로 옮길 때 쓴다.
     * 종목코드는 시드에 있으면 그 값을 쓴다.
     */
    public static CompanyCatalog of(Map<String, String> names, Map<String, List<String>> aliases) {
        List<CompanyInfo> out = new ArrayList<>();
        names.forEach((code, name) -> out.add(new CompanyInfo(code, name, name, stockCodeOf(code),
                aliases.getOrDefault(name, List.of()), true)));
        return CompanyCatalog.of(out);
    }

    /** 시드의 고유번호 → 짧은 이름(시드 순서). 회사 목록 순서가 드러나는 문구를 확인할 때 쓴다. */
    public static Map<String, String> seedNames() {
        Map<String, String> out = new LinkedHashMap<>();
        SEED.forEach(c -> out.put(c.corpCode(), c.shortName()));
        return out;
    }

    /** 고유번호 → 짧은 이름만으로 만든다(별칭 없음). */
    public static CompanyCatalog of(Map<String, String> names) {
        return of(names, Map.of());
    }

    private static String stockCodeOf(String corpCode) {
        return SEED.stream().filter(c -> c.corpCode().equals(corpCode)).findFirst().map(CompanyInfo::stockCode).orElse(null);
    }
}
