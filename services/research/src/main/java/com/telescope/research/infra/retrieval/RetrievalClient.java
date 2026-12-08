package com.telescope.research.infra.retrieval;

import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.dashboard.dto.MetricKeyResponse;
import com.telescope.research.infra.retrieval.dto.DocumentSearchResult;
import com.telescope.research.document.dto.DocumentUnit;
import com.telescope.research.document.dto.DocumentUnitText;
import com.telescope.research.filing.dto.FilingDocumentTable;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingTableResponse;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.infra.retrieval.dto.NewsSearchResult;

import java.time.LocalDate;
import java.util.List;

/** 화면용 읽기 전용 조회. 구현체만 HTTP를 알고, 데이터 판은 호출자가 선택한다. */
public interface RetrievalClient {
    FilingTableResponse table(RetrievalVersion version, String tableId);

    List<FilingNoteTable> noteTables(RetrievalVersion version, FilingNoteQuery query);

    /** 공용 문서의 원문 단위 목록. {@code docVersion}은 문서 내용 버전({@code 문서 키@지문})이다. */
    List<DocumentUnit> documentUnits(String docVersion);

    /** 원문 단위 하나의 본문. 없으면 {@code C002}. */
    DocumentUnitText documentUnit(String docVersion, String unitId);

    /** 공시 원문·IR 자료 안의 표 하나. 없으면 {@code C002}. */
    FilingDocumentTable documentTable(RetrievalVersion version, String tableId);

    List<FilingSearchItem> search(RetrievalVersion version, String query);

    /**
     * 공용 문서 내용 검색(#539). 문장을 벡터로 바꾸는 일은 retrieval이 한다({@code embed}는 판의 임베딩 모델).
     * {@code documents} 안에서만 찾고, 기준 시점 이후 발행 조각은 내지 않는다. 받지 못하면 {@code F002}.
     */
    DocumentSearchResult searchDocuments(RetrievalVersion version, String embed, LocalDate asOfDate, String query,
                                         int limit, String corpCode, List<SearchDocument> documents);

    /** 검색을 허용한 문서 하나: 문서 버전 번호 → 문서 내용 버전({@code 문서 키@지문}). */
    record SearchDocument(String documentVersionId, String docVersion) {
    }

    DashboardResponse metrics(RetrievalVersion version, List<String> companies, List<String> metrics,
                              String from, String to);

    /**
     * 지표 조회에 쓸 수 있는 계정 키 목록(#540). 판과 상관없는 retrieval 계정 사전이다. 받지 못하거나 모양이 틀리면
     * {@code F002}, 내부 인증 실패는 다른 조회와 같이 {@code C999}.
     */
    List<MetricKeyResponse> metricKeys();

    /**
     * 회사 재무 차트(ChartSpec v1). 잘못된 프리셋 인자는 {@code C001}, 판 파일이 저장소에 없으면
     * {@link RetrievalVersionNotFoundException}({@code F002}).
     *
     * @param asOfDate 기준 시점. 분석 당시 차트(#482)에만 주고, 둘러보기는 {@code null}(판 전체)
     */
    ChartSpecResponse chart(RetrievalVersion version, LocalDate asOfDate, ChartRequest request);
    /**
     * 화면 뉴스 검색(#611). 판 전체에서 찾는다(기준 시점 없음). 판에 뉴스가 없으면 {@link NewsUnavailableException},
     * 검색어가 틀리면 {@code C001}, 받지 못하면 {@code F002}.
     *
     * @param q         검색어. 회사 이름은 retrieval이 회사 조건으로 바꾼다. 없으면 {@code null}
     * @param companies 화면 회사 이름({@code SKT, KT, LGU+, SKB}). 없으면 빈 목록
     * @param limit     최대 건수(1~100)
     */
    NewsSearchResult searchNews(RetrievalVersion version, String q, List<String> companies, int limit);

    /**
     * 기사 하나의 {@code Doc}(#611). 옛 ID(별칭)로 찾으면 새 ID로 돌려준다. 없으면 {@code C002},
     * 판에 뉴스가 없으면 {@link NewsUnavailableException}({@code C002}), 받지 못하면 {@code F002}.
     */
    NewsDocumentResponse newsArticle(RetrievalVersion version, String articleId);
}
