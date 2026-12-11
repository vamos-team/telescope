package com.telescope.research.datasync.service;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.ConstructorBinding;
import org.springframework.boot.context.properties.bind.DefaultValue;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * 재무 데이터 적재 설정({@code app.datasync}).
 *
 * @param corpCodes     대상 회사 DART 고유번호. 비어 있으면 적재를 시작하지 않는다
 * @param years         공시 접수 기간. 오늘부터 몇 년 전까지 받을지
 * @param companyNames  DART 고유번호 → 회사 이름(업로드 회사 목록과 같은 이름). 적재 결과에는 고유번호만 오므로 공용 문서를
 *                      등록할 때 이 대응으로 회사를 채운다(#288). 대상 회사는 모두 이름이 있어야 한다
 * @param companyAliases 회사 이름 → 검색어에서 그 회사를 가리키는 별칭 목록(#799). 짧은 이름 자신은 자동으로 매칭되므로
 *                      여기에는 추가 별칭(예: SKT의 {@code sk텔레콤})만 적는다. 검색어 회사 파싱({@link #aliasToName()})에 쓴다
 */
@ConfigurationProperties(prefix = "app.datasync")
public record DataSyncProperties(
        List<String> corpCodes,
        @DefaultValue("5") int years,
        Map<String, String> companyNames,
        Map<String, List<String>> companyAliases,
        Duration staleAfter
) {

    /** ai에 연속으로 닿지 못한 적재를 끝내는 기본 시간(#874). 주기 갱신의 기본값({@code app.job.reconcile.stale-after})과 같다. */
    public static final Duration DEFAULT_STALE_AFTER = Duration.ofHours(1);

    /**
     * 값이 없거나 비어 있으면 빈 목록으로 둔다. 앞뒤 공백은 뺀다. 이름이 없거나 공백뿐인 대상 회사가 있으면 기동하지 않는다.
     * {@code staleAfter}가 없으면 {@link #DEFAULT_STALE_AFTER}, 0 이하면 기동하지 않는다.
     */
    @ConstructorBinding
    public DataSyncProperties {
        staleAfter = staleAfter == null ? DEFAULT_STALE_AFTER : staleAfter;
        if (staleAfter.isZero() || staleAfter.isNegative()) {
            throw new IllegalStateException("app.datasync.stale-after는 0보다 커야 합니다.");
        }
        corpCodes = corpCodes == null ? List.of() : corpCodes.stream().map(String::strip).filter(s -> !s.isEmpty()).toList();
        if (years < 1) {
            throw new IllegalStateException("app.datasync.years는 1 이상이어야 합니다.");
        }
        Map<String, String> names = companyNames == null ? Map.of() : Map.copyOf(companyNames);
        companyNames = names;
        companyAliases = companyAliases == null ? Map.of() : Map.copyOf(companyAliases);
        List<String> unnamed = corpCodes.stream()
                .filter(code -> names.get(code) == null || names.get(code).isBlank()).toList();
        if (!unnamed.isEmpty()) {
            throw new IllegalStateException("app.datasync.company-names에 이름이 없는 대상 회사가 있습니다: " + unnamed);
        }
    }

    /** 만료 시간을 기본값으로 둔다. 만료와 상관없는 곳(테스트 등)이 예전 모양 그대로 만들 때 쓴다. */
    public DataSyncProperties(List<String> corpCodes, int years, Map<String, String> companyNames,
                              Map<String, List<String>> companyAliases) {
        this(corpCodes, years, companyNames, companyAliases, null);
    }

    /**
     * 검색어에서 회사를 찾는 대응: 소문자 낱말 → 저장한 회사 이름. 짧은 이름 자신과 설정한 별칭을 모두 담는다.
     * 공용 문서·뉴스 목록 검색과 실시간 뉴스 검색(#799)이 같은 규칙을 쓰게 하는 단일 소스다.
     */
    public Map<String, String> aliasToName() {
        Map<String, String> out = new LinkedHashMap<>();
        for (String name : companyNames.values()) {
            out.put(name.toLowerCase(Locale.ROOT), name);
        }
        companyAliases.forEach((name, aliases) -> {
            if (aliases != null) {
                for (String alias : aliases) {
                    if (alias != null && !alias.isBlank()) {
                        out.put(alias.strip().toLowerCase(Locale.ROOT), name);
                    }
                }
            }
        });
        return Map.copyOf(out);
    }
}
