package com.telescope.research.infra.retrieval;

import com.telescope.research.dashboard.dto.DashboardResponse;
import com.telescope.research.filing.dto.FilingNoteQuery;
import com.telescope.research.filing.dto.FilingNoteTable;
import com.telescope.research.filing.dto.FilingSearchItem;
import com.telescope.research.filing.dto.FilingTableResponse;

import java.util.List;

/** 화면용 읽기 전용 조회. 구현체만 HTTP를 알고, 데이터 판은 호출자가 선택한다. */
public interface RetrievalClient {
    FilingTableResponse table(RetrievalVersion version, String tableId);

    List<FilingNoteTable> noteTables(RetrievalVersion version, FilingNoteQuery query);

    List<FilingSearchItem> search(RetrievalVersion version, String query);

    DashboardResponse metrics(RetrievalVersion version, List<String> companies, List<String> metrics,
                              String from, String to);
}
