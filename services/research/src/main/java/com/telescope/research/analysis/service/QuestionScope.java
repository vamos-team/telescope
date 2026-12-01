package com.telescope.research.analysis.service;

import tools.jackson.databind.node.JsonNodeFactory;

import java.util.Collection;
import java.util.HashSet;
import java.util.Set;

/**
 * 질문 생성 결과의 질문 근거({@code questions[].cite})로 인정하는 것(#219, analysis.md A21).
 *
 * <ul>
 *   <li>허용 문서 {@code doc:{id}}·{@code doc:{id}#f{번호}}: 허용 문서는 이미 기준 시점 이하로 골랐다</li>
 *   <li>넘긴 주장의 근거로 남아 있는 ID: 분석 결과를 저장할 때 범위와 발행일(기준 시점 이하)을 확인했다</li>
 * </ul>
 * 질문의 근거에는 발행일이 없고, 표 셀·대시보드는 캔버스 상태에 발행일이 없어 그 밖의 표 셀·대시보드 근거는 기준 시점을
 * 확인할 수 없다. 그래서 인정하지 않는다. 앞뒤 대괄호는 있어도 없어도 된다.
 */
public final class QuestionScope {

    private final EvidenceScope documents;
    private final Set<String> claimCites;

    private QuestionScope(EvidenceScope documents, Set<String> claimCites) {
        this.documents = documents;
        this.claimCites = claimCites;
    }

    /**
     * @param documentVersionIds 바탕 분석에 허용한 문서 버전 번호
     * @param claimCites         넘긴 주장의 근거 ID(분석 결과에 남은 것)
     */
    public static QuestionScope of(Collection<Long> documentVersionIds, Collection<String> claimCites) {
        Set<String> cites = new HashSet<>();
        claimCites.forEach(c -> {
            if (c != null) {
                cites.add(normalize(c));
            }
        });
        // 카드 없이 만들면 문서 근거만 인정하는 범위가 된다
        return new QuestionScope(EvidenceScope.of(JsonNodeFactory.instance.arrayNode(),
                documentVersionIds), cites);
    }

    /** 질문 근거로 인정하는지. */
    public boolean allows(String cite) {
        if (cite == null) {
            return false;
        }
        return documents.allows(cite) || claimCites.contains(normalize(cite));
    }

    private static String normalize(String cite) {
        String id = cite.strip();
        if (id.length() >= 2 && id.startsWith("[") && id.endsWith("]")) {
            id = id.substring(1, id.length() - 1).strip();
        }
        return id;
    }
}
