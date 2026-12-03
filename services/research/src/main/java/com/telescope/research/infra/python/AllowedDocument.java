package com.telescope.research.infra.python;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;

/**
 * 분석·예측에서 근거로 읽어도 되는 문서 하나(ai-contract 2.14).
 * 서버가 기준 시점 이전에 발행되고 자료 준비가 끝난 것만 골라 싣는다. 내용은 싣지 않는다.
 *
 * @param documentId        문서 식별자. ai가 캔버스 문서 카드({@code docId})와 이 허용 문서를 잇는 데 쓴다
 * @param documentVersionId 문서 버전 식별자. 근거 ID {@code doc:{id}}의 {@code id}다(C10)
 * @param role              예산서({@code BUDGET}, 최대 1개) 또는 근거자료({@code EVIDENCE})
 * @param company           회사(공용 문서가 아니면 없을 수 있음)
 * @param publishedDate     발행일. 기준 시점보다 뒤일 수 없다
 * @param docVersion        공용 문서(공시·IR)의 내용 버전 {@code 문서 키@지문}(#288). retrieval이 ChromaDB 조각·원문 표에서
 *                          이 버전만 찾는다. 업로드 문서는 {@code null}
 */
public record AllowedDocument(
        @NotBlank String documentId,
        @NotBlank String documentVersionId,
        @NotNull Role role,
        String company,
        @NotNull LocalDate publishedDate,
        String docVersion
) {

    /** 문서가 분석에서 맡는 역할. */
    public enum Role {
        /** 검토 대상 예산서 */
        BUDGET,
        /** 근거자료 */
        EVIDENCE
    }
}
