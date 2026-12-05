package com.telescope.research.infra.retrieval;

import com.telescope.research.dashboard.dto.ChartRequest;
import com.telescope.research.dashboard.dto.ChartSpecResponse;
import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.document.dto.DocumentUnit;
import com.telescope.research.document.dto.DocumentUnitText;
import com.telescope.research.filing.dto.FilingDocumentTable;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingTableResponse;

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

    DashboardResponse metrics(RetrievalVersion version, List<String> companies, List<String> metrics,
                              String from, String to);

    /** 회사 재무 차트(ChartSpec v1). 잘못된 프리셋 인자는 {@code C001}. */
    ChartSpecResponse chart(RetrievalVersion version, ChartRequest request);
}
