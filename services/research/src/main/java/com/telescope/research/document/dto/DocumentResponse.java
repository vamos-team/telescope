package com.telescope.research.document.dto;

import com.telescope.research.document.entity.DocumentSummary;
import com.telescope.research.document.entity.DocumentVersion;

import java.time.LocalDate;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 문서 하나(프론트 명세의 {@code Doc}). 문서 카드와 근거 사이드바가 쓴다.
 *
 * @param id        문서 ID
 * @param kind      종류. 사용자 업로드는 {@code internal}, 공용 문서는 {@code dart}(공시 원문)·{@code ir}·{@code prelim}(잠정실적)
 * @param company   회사
 * @param title     제목
 * @param publisher 출처
 * @param date      발행일
 * @param summary   요약. 자료 준비가 끝나기 전이거나 ai 결과에 없으면 비어 있다
 * @param summaryVersion 요약을 만든 버전({@code 프롬프트 버전:모델}, 예: {@code dart-summary-1:gpt-6.1-terra}). 공용 문서의
 *                  적재 요약에만 있고, 요약이 없거나 사용자 업로드면 {@code null}. 화면이 AI 요약임을 표시하는 데 쓴다(#782)
 * @param figures   수치 목록({@code label, value, unit, period}). 없으면 빈 목록
 * @param tags      개념 태그 목록. 없으면 빈 목록
 * @param url       원문 주소. DART 공시만 있고 IR과 사용자 업로드는 빈 값
 * @param uploaded  사용자가 올린 문서인지
 * @param documentKey 공용 문서의 고유 키({@code dart:접수번호}, {@code prelim:접수번호}, {@code ir:고유번호:2026Q1}). 사용자 업로드는 {@code null}
 */
public record DocumentResponse(
        Long id,
        String kind,
        String company,
        String title,
        String publisher,
        LocalDate date,
        String summary,
        String summaryVersion,
        List<Object> figures,
        List<Object> tags,
        String url,
        boolean uploaded,
        String documentKey
) implements DocumentView {
    private static final Pattern DART_KEY = Pattern.compile("(?:dart|prelim):([0-9]{14})");
    private static final String DART_VIEWER = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=";

    /**
     * 공용 문서(공시·IR)의 버전을 응답으로 바꾼다. 수치·태그는 저장하지 않아 비워 둔다.
     *
     * @param summary 그 버전의 가장 최근 요약. 없으면 {@code null}이고 요약·요약 버전이 모두 비어 있다
     */
    public static DocumentResponse publicOf(DocumentVersion version, DocumentSummary summary) {
        String documentKey = version.getDocument().getDocumentKey();
        return new DocumentResponse(version.getDocument().getId(),
                version.getDocument().getDocumentType().toLowerCase(Locale.ROOT), version.getDocument().getCompany(),
                version.getDocument().getTitle(), version.getSource(), version.getPublishedDate(),
                summary == null ? null : summary.getSummary(), summary == null ? null : summary.getSummaryVersion(),
                List.of(), List.of(), originalUrl(documentKey), false, documentKey);
    }

    /** DART 공시의 원문 주소. 문서 키에 접수번호가 있는 공시 원문·잠정실적만 있고, IR은 주소를 저장하지 않아 빈 값이다(#399). */
    private static String originalUrl(String documentKey) {
        Matcher matcher = DART_KEY.matcher(documentKey == null ? "" : documentKey);
        return matcher.matches() ? DART_VIEWER + matcher.group(1) : "";
    }
}
