package com.telescope.research.infra.python;

import com.fasterxml.jackson.annotation.JsonInclude;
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
 * @param companies     대상 회사 목록(#902). {@code corpCodes}와 같은 회사를 같은 순서로 담고 이름·종목코드·뉴스 검색어를 더한다.
 *                      수집기·적재기가 받을 때만 job-shell이 넘긴다. 예전 job-shell·수집기와 맞도록 {@code corpCodes}는 그대로 둔다
 */
public record DataSyncRequest(
        @NotBlank String dataSyncRunId,
        @NotEmpty List<String> corpCodes,
        @NotNull LocalDate start,
        @NotNull LocalDate end,
        ActiveVersion activeVersion,
        boolean force,
        List<Company> companies,
        @JsonInclude(JsonInclude.Include.NON_NULL) LlmRef llm
) implements LlmAware<DataSyncRequest> {
    /** LLM 설정 없이 만든다(#986 이전 모양). 작업을 보낼 때 {@code JobService}가 {@link #withLlm}으로 채운다. */
    public DataSyncRequest(String dataSyncRunId, List<String> corpCodes, LocalDate start, LocalDate end, ActiveVersion activeVersion, boolean force, List<Company> companies) {
        this(dataSyncRunId, corpCodes, start, end, activeVersion, force, companies, null);
    }

    @Override
    public DataSyncRequest withLlm(LlmRef llm) {
        return new DataSyncRequest(dataSyncRunId, corpCodes, start, end, activeVersion, force, companies, llm);
    }

    public DataSyncRequest {
        companies = companies == null ? List.of() : List.copyOf(companies);
    }

    /** 회사 목록 없이 만든다(회사 정보가 필요 없는 테스트). */
    public DataSyncRequest(String dataSyncRunId, List<String> corpCodes, LocalDate start, LocalDate end,
                           ActiveVersion activeVersion, boolean force) {
        this(dataSyncRunId, corpCodes, start, end, activeVersion, force, List.of());
    }

    /** 비교 기준 없이, 건너뛰기를 허용하는 요청. */
    public DataSyncRequest(String dataSyncRunId, List<String> corpCodes, LocalDate start, LocalDate end) {
        this(dataSyncRunId, corpCodes, start, end, null, false);
    }

    /**
     * 적재 대상 회사 한 곳(#902, {@code ai-contract.md} 데이터 적재). 수집기가 회사 하드코딩 대신 이 값으로 수집하게 한다(#904).
     *
     * @param corpCode    DART 고유번호
     * @param shortName   화면·데이터의 회사 키(예: SKT)
     * @param name        정식 이름
     * @param stockCode   종목코드. 비상장이면 {@code null}(시세·애널리스트 리포트 수집 없음)
     * @param newsQueries 뉴스 검색어. 비면 수집기가 정식 이름을 쓴다
     * @param irLinks     관리자가 넣은 분기별 IR 링크(#914). 링크 수집기(#915)가 받는다. 없으면 빈 목록
     */
    public record Company(String corpCode, String shortName, String name, String stockCode, List<String> newsQueries,
                          List<IrLink> irLinks) {

        public Company {
            irLinks = irLinks == null ? List.of() : List.copyOf(irLinks);
        }

        /** IR 링크 없이 만든다. */
        public Company(String corpCode, String shortName, String name, String stockCode, List<String> newsQueries) {
            this(corpCode, shortName, name, stockCode, newsQueries, List.of());
        }
    }

    /**
     * 분기 IR 링크 하나(#914, {@code ai-contract.md} 2.13). 수집기에는 {@code company["ir_links"]}로 간다.
     *
     * @param fiscalPeriod  분기(예: 2025Q3)
     * @param url           IR PDF 주소(http·https)
     * @param publishedDate 발표일. 수집기가 문서 발행일로 그대로 쓴다
     */
    public record IrLink(String fiscalPeriod, String url, LocalDate publishedDate) {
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
