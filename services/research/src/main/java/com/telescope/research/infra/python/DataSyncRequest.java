package com.telescope.research.infra.python;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

/**
 * 재무 데이터 적재 요청(#135). ai/server가 수집기·적재기를 돌려 새 DuckDB 파일을 만든다.
 *
 * @param dataSyncRunId 실행 번호. 새 DuckDB 파일 이름(finance-&lt;번호&gt;.duckdb)에 쓰인다
 * @param corpCodes     대상 회사 DART 고유번호
 * @param start         공시 접수 기간 시작
 * @param end           공시 접수 기간 끝
 * @param activeVersion 비교 기준 판(#487). 워커는 이 판의 단계별 지문과 비교해 바뀐 단계만 다시 만든다. 활성 판이 없거나
 *                      강제로 다시 만들면 {@code null}
 * @param force         건너뛰기 없이 전체를 다시 만들지(관리자 수동 실행, #487)
 */
public record DataSyncRequest(
        @NotBlank String dataSyncRunId,
        @NotEmpty List<String> corpCodes,
        @NotNull LocalDate start,
        @NotNull LocalDate end,
        ActiveVersion activeVersion,
        boolean force
) {
    /** 비교 기준 없이, 건너뛰기를 허용하는 요청. */
    public DataSyncRequest(String dataSyncRunId, List<String> corpCodes, LocalDate start, LocalDate end) {
        this(dataSyncRunId, corpCodes, start, end, null, false);
    }

    /**
     * 비교 기준 판(#487).
     *
     * @param dataVersionId     판 번호
     * @param duckdbPath        판 파일 위치(운영은 S3 키). 일부 단계만 건너뛸 때 워커가 이 판을 받아 바뀐 부분만 다시 만든다
     * @param stageFingerprints 판을 만든 단계별 입력 지문. 지문 없이 만든 판이면 {@code null}이고 워커는 전체를 다시 만든다
     */
    public record ActiveVersion(Long dataVersionId, String duckdbPath, Map<String, String> stageFingerprints) {
    }
}
