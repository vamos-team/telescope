package com.telescope.research.datasync.service;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

import java.util.List;
import java.util.Map;

/**
 * 재무 데이터 적재 설정({@code app.datasync}).
 *
 * @param corpCodes    대상 회사 DART 고유번호. 비어 있으면 적재를 시작하지 않는다
 * @param years        공시 접수 기간. 오늘부터 몇 년 전까지 받을지
 * @param companyNames DART 고유번호 → 회사 이름(업로드 회사 목록과 같은 이름). 적재 결과에는 고유번호만 오므로 공용 문서를
 *                     등록할 때 이 대응으로 회사를 채운다(#288). 대상 회사는 모두 이름이 있어야 한다
 */
@ConfigurationProperties(prefix = "app.datasync")
public record DataSyncProperties(
        List<String> corpCodes,
        @DefaultValue("5") int years,
        Map<String, String> companyNames
) {

    /** 값이 없거나 비어 있으면 빈 목록으로 둔다. 앞뒤 공백은 뺀다. 이름이 없거나 공백뿐인 대상 회사가 있으면 기동하지 않는다. */
    public DataSyncProperties {
        corpCodes = corpCodes == null ? List.of() : corpCodes.stream().map(String::strip).filter(s -> !s.isEmpty()).toList();
        if (years < 1) {
            throw new IllegalStateException("app.datasync.years는 1 이상이어야 합니다.");
        }
        Map<String, String> names = companyNames == null ? Map.of() : Map.copyOf(companyNames);
        companyNames = names;
        List<String> unnamed = corpCodes.stream()
                .filter(code -> names.get(code) == null || names.get(code).isBlank()).toList();
        if (!unnamed.isEmpty()) {
            throw new IllegalStateException("app.datasync.company-names에 이름이 없는 대상 회사가 있습니다: " + unnamed);
        }
    }
}
