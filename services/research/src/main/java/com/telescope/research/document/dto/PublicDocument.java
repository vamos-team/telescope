package com.telescope.research.document.dto;

import java.time.LocalDate;

/**
 * 적재 배치가 판에 넣은 공용 문서 하나(적재 결과 {@code documentList}의 준비된 항목, #288·#325).
 * 계약 확인은 읽는 쪽(datasync)이 끝낸 값이다.
 *
 * @param documentKey   ingestion 문서 키(예: {@code dart:20260515000123})
 * @param docVersion    내용 버전 {@code 문서 키@지문}
 * @param company       회사 이름(설정의 고유번호 대응으로 채움)
 * @param documentType  {@code DART}, {@code IR}, {@code PRELIM}
 * @param title         제목
 * @param publishedDate 발행일(공시 접수일)
 * @param validTo       정정공시로 대체된 날. 없으면 {@code null}
 * @param sha256        원본 파일 지문. 없으면 {@code null}
 * @param summary       전체 요약. 없으면 {@code null}
 * @param summaryVersion 요약 버전. 요약이 없으면 {@code null}
 */
public record PublicDocument(
        String documentKey,
        String docVersion,
        String company,
        String documentType,
        String title,
        LocalDate publishedDate,
        LocalDate validTo,
        String sha256,
        String summary,
        String summaryVersion
) {
}
