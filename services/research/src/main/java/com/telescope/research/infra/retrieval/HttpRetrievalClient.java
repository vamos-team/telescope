package com.telescope.research.infra.retrieval;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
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
import com.telescope.research.filing.dto.TableGoneResponse;
import com.telescope.research.infra.retrieval.dto.DatasetResponse;
import com.telescope.research.infra.retrieval.dto.NewsSearchResult;
import com.telescope.research.document.dto.NewsDocumentResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.MediaType;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientResponseException;
import tools.jackson.databind.json.JsonMapper;

import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/**
 * retrieval 오류의 code를 해석한다. 내부 경로와 예외 원문은 화면에 전달하지 않는다.
 *
 * <p>동시에 기다리는 요청 수를 제한한다(#404). retrieval이 느리거나 멈춰도 이 서버의 요청 처리 자리(기본 200개)를
 * 모두 차지하지 않아, 다른 기능은 계속 동작한다. 자리가 없으면 잠깐 기다린 뒤 {@code F002}로 거절한다. 기다리는 요청도
 * 처리 자리를 쓰므로 동시 요청 수만큼만 기다리게 하고, 넘치면 바로 거절한다.
 */
@Slf4j
public class HttpRetrievalClient implements RetrievalClient {
    private static final JsonMapper JSON = JsonMapper.builder().build();
    private final RestClient client;
    private final Semaphore slots;
    private final int maxWaiting;
    private final Duration maxWait;

    /**
     * 동시 요청 수를 제한하는 클라이언트를 만든다.
     *
     * @param maxConcurrent 동시에 보내는 요청 수. 자리를 기다릴 수 있는 요청 수도 같다
     * @param maxWait       자리를 기다리는 최대 시간
     */
    public HttpRetrievalClient(RestClient client, int maxConcurrent, Duration maxWait) {
        this.client = client;
        this.slots = new Semaphore(maxConcurrent);
        this.maxWaiting = maxConcurrent;
        this.maxWait = maxWait;
    }

    @Override
    public FilingTableResponse table(RetrievalVersion version, String tableId) {
        FilingTableResponse result = post("/internal/v1/filings/tables/{tableId}", new TableRequest(version),
                FilingTableResponse.class, tableId);
        requireVersion(result.dataset(), version);
        if (!Objects.equals(result.tableId(), tableId) || result.cols() == null || result.colPeriods() == null
                || result.rows() == null || result.raw() == null || result.headerRows() == null || result.labelCols() == null
                || result.colPeriods().size() != result.cols().size()
                || result.rows().stream().anyMatch(r -> r == null || r.r() == null || r.values() == null || r.acodes() == null
                || r.values().size() != result.cols().size() || r.acodes().size() != result.cols().size())) {
            throw unavailable();
        }
        return result;
    }

    @Override
    public List<FilingNoteTable> noteTables(RetrievalVersion version, FilingNoteQuery query) {
        NotesResponse result = post("/internal/v1/filings/notes",
                new NotesRequest(version, query.rceptNo(), query.noteNo(), query.basis()), NotesResponse.class, null);
        requireVersion(result.dataset(), version);
        if (result.data() == null || result.data().stream().anyMatch(t -> t == null || t.tableId() == null)) {
            throw unavailable();
        }
        return result.data();
    }

    @Override
    public List<DocumentUnit> documentUnits(String docVersion) {
        UnitsResponse result = post("/internal/v1/documents/units", new UnitsRequest(docVersion), UnitsResponse.class, null);
        if (result.data() == null || result.data().stream().anyMatch(u -> u == null || u.unitId() == null)) {
            throw unavailable();
        }
        return result.data();
    }

    @Override
    public DocumentUnitText documentUnit(String docVersion, String unitId) {
        DocumentUnitText result = post("/internal/v1/documents/unit", new UnitRequest(docVersion, unitId),
                DocumentUnitText.class, null);
        if (!unitId.equals(result.unitId()) || result.text() == null || result.tableIds() == null) {
            throw unavailable();
        }
        return result;
    }

    @Override
    public FilingDocumentTable documentTable(RetrievalVersion version, String tableId) {
        FilingDocumentTable result = post("/internal/v1/documents/table", new DocumentTableRequest(version, tableId),
                FilingDocumentTable.class, tableId);
        requireVersion(result.dataset(), version);
        if (!tableId.equals(result.tableId()) || result.rows() == null) {
            throw unavailable();
        }
        return result;
    }

    @Override
    public List<FilingSearchItem> search(RetrievalVersion version, String query) {
        SearchResponse result = post("/internal/v1/filings/search", new SearchRequest(version, query, 20),
                SearchResponse.class, null);
        requireVersion(result.dataset(), version);
        if (result.data() == null || result.data().stream().anyMatch(r -> r == null || r.tableId() == null || r.hits() == null)) {
            throw unavailable();
        }
        return result.data();
    }

    @Override
    public DashboardResponse metrics(RetrievalVersion version, List<String> companies, List<String> metrics,
                                     String from, String to) {
        DashboardResponse result = post("/internal/v1/financials/metrics",
                new MetricsRequest(version, companies, metrics, from, to), DashboardResponse.class, null);
        requireVersion(result.dataset(), version);
        if (result.values() == null || result.missing() == null
                || result.values().stream().anyMatch(v -> v == null || v.metric() == null || v.period() == null || v.value() == null)
                || result.missing().stream().anyMatch(v -> v == null || v.metric() == null || v.period() == null || v.reason() == null)) {
            throw unavailable();
        }
        return result;
    }

    @Override
    public ChartSpecResponse chart(RetrievalVersion version, LocalDate asOfDate, ChartRequest request) {
        ChartSpecResponse result = post("/internal/v1/viz/chart", new ChartCall(version,
                asOfDate == null ? null : asOfDate.toString(), request.kind(), request.company(),
                request.period(), request.basis(), request.unit()), ChartSpecResponse.class, null);
        requireVersion(result.dataset(), version);
        if (!Integer.valueOf(1).equals(result.specVersion()) || !request.kind().equals(result.kind())
                || result.chartType() == null || result.title() == null || result.unit() == null
                || result.companies() == null || result.labels() == null
                || result.series() == null || result.referenceLines() == null || result.missingCount() == null
                || result.series().stream().anyMatch(s -> s == null || s.name() == null || s.format() == null
                || s.mark() == null || s.points() == null || s.points().size() != result.labels().size()
                || s.points().stream().anyMatch(p -> p == null || p.cites() == null || p.citesComplete() == null))) {
            throw unavailable();
        }
        return result;
    }

    /**
     * 계정 키 목록(#540). retrieval 계약: {@code GET /internal/v1/financials/metrics/keys} →
     * {@code { keys: [{ id, name, kind, quarterly, separateFor }] }}. 모양이 틀리거나 받지 못하면 {@code F002}.
     * 내부 인증 실패는 다른 retrieval 조회와 같이 설정 오류라 {@code C999}다(api-spec 6.1).
     */
    @Override
    public List<MetricKeyResponse> metricKeys() {
        MetricKeysResponse result = call(() -> client.get().uri("/internal/v1/financials/metrics/keys")
                .accept(MediaType.APPLICATION_JSON).retrieve().body(MetricKeysResponse.class), null);
        if (result.keys() == null || result.keys().isEmpty()
                || result.keys().stream().anyMatch(k -> k == null || k.id() == null || k.id().isBlank()
                || k.name() == null || k.kind() == null
                || (k.separateFor() != null && k.separateFor().stream().anyMatch(c -> c == null || c.isBlank())))) {
            throw unavailable();
        }
        return result.keys().stream().map(k -> new MetricKeyResponse(k.id(), k.name(), k.kind(), k.quarterly(),
                k.separateFor() == null ? List.of() : List.copyOf(k.separateFor()))).toList();
    }

    /**
     * 공용 문서 내용 검색(#539). 계약은 {@code docs/backend/filing.md} "#539" 절. 응답의 판 번호가 다르거나
     * 목록이 없으면 {@code F002}. 조각의 문서 범위는 부르는 쪽이 허용 목록과 다시 대조한다.
     */
    @Override
    public DocumentSearchResult searchDocuments(RetrievalVersion version, String embed, LocalDate asOfDate, String query,
                                                int limit, String corpCode, List<SearchDocument> documents) {
        DocumentSearchResult result = post("/internal/v1/documents/search",
                new DocumentSearchRequest(version, asOfDate.toString(), embed, query, limit, corpCode, documents),
                DocumentSearchResult.class, null);
        requireVersion(result.dataset(), version);
        if (result.hits() == null || result.missingDocuments() == null
                || result.hits().stream().anyMatch(h -> h == null || h.documentVersionId() == null || h.text() == null)) {
            throw unavailable();
        }
        return result;
    }

    /**
     * 화면 뉴스 검색(#611, {@code docs/ai/api-spec.md} 3.9). 판이 다르거나 기사 모양이 계약과 다르면 {@code F002}.
     */
    @Override
    public NewsSearchResult searchNews(RetrievalVersion version, String q, List<String> companies, int limit) {
        NewsSearchResult result = post("/internal/v1/news/search",
                new NewsSearchRequest(version, q, companies.isEmpty() ? null : companies, limit),
                NewsSearchResult.class, null);
        requireVersion(result.dataset(), version);
        if (result.data() == null || result.total() == null
                || result.data().stream().anyMatch(h -> h == null || !validNews(h.doc()) || h.why() == null)) {
            throw unavailable();
        }
        return result;
    }

    /**
     * 기사 하나(#611). 응답의 {@code doc}만 화면에 넘긴다. 옛 ID로 찾았으면 새 ID가 온다.
     */
    @Override
    public NewsDocumentResponse newsArticle(RetrievalVersion version, String articleId) {
        NewsArticleResponse result = post("/internal/v1/news/articles/{articleId}", new TableRequest(version),
                NewsArticleResponse.class, articleId);
        requireVersion(result.dataset(), version);
        if (!validNews(result.doc())) {
            throw unavailable();
        }
        return result.doc();
    }

    /** 뉴스 {@code Doc}이 계약 모양인지: {@code news:} ID, 종류, 제목·언론사·발행일, 빈 목록 칸. */
    private static boolean validNews(NewsDocumentResponse doc) {
        return doc != null && doc.id() != null && doc.id().startsWith(NewsDocumentResponse.ID_PREFIX)
                && doc.id().length() > NewsDocumentResponse.ID_PREFIX.length() && "news".equals(doc.kind())
                && doc.title() != null && doc.publisher() != null && doc.date() != null && doc.company() != null
                && doc.figures() != null && doc.tags() != null && doc.url() != null && !doc.uploaded();
    }

    private <T> T post(String path, Object request, Class<T> type, String tableId) {
        return call(() -> client.post().uri(path, tableId == null ? new Object[0] : new Object[]{tableId})
                .contentType(MediaType.APPLICATION_JSON).accept(MediaType.APPLICATION_JSON)
                .body(request).retrieve().body(type), tableId);
    }

    /** 자리를 잡고 retrieval을 부른다. 오류 응답은 {@link #translate}로, 그 밖의 실패와 빈 응답은 {@code F002}로 바꾼다. */
    private <T> T call(java.util.function.Supplier<T> request, String tableId) {
        acquireSlot();
        try {
            T result = request.get();
            if (result == null) {
                throw unavailable();
            }
            return result;
        } catch (RestClientResponseException e) {
            throw translate(e, tableId);
        } catch (BusinessException e) {
            throw e;
        } catch (RuntimeException e) {
            log.warn("retrieval 조회 실패: {}", e.getClass().getSimpleName());
            throw unavailable();
        } finally {
            slots.release();
        }
    }

    /** 요청 자리를 하나 잡는다. 정해진 시간 안에 자리가 나지 않거나 기다리는 요청이 이미 많으면 {@code F002}. */
    private void acquireSlot() {
        try {
            if (slots.tryAcquire() || (slots.getQueueLength() < maxWaiting
                    && slots.tryAcquire(maxWait.toMillis(), TimeUnit.MILLISECONDS))) {
                return;
            }
            log.warn("retrieval 동시 요청이 가득 차 거절");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        throw unavailable();
    }

    private static BusinessException translate(RestClientResponseException error, String tableId) {
        int status = error.getStatusCode().value();
        log.warn("retrieval 오류 응답: status={}", status);
        RetrievalError body;
        try {
            body = JSON.readValue(error.getResponseBodyAsString(), RetrievalError.class);
        } catch (RuntimeException e) {
            return unavailable();
        }
        if (body == null) {
            return unavailable();
        }
        if (status == 404 && "NEWS_NOT_FOUND".equals(body.code())) {
            return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        if (status == 422 && "NEWS_UNAVAILABLE".equals(body.code())) {
            return new NewsUnavailableException();
        }
        if (status == 404 && ("UNIT_NOT_FOUND".equals(body.code())
                || "TABLE_NOT_FOUND".equals(body.code()) && tableId != null)) {
            return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        if (status == 410 && "TABLE_GONE".equals(body.code()) && tableId != null) {
            String replacement = body.supersededBy();
            if (replacement != null && !FilingTableResponse.isTableId(replacement)) {
                return unavailable();
            }
            return new BusinessException(ErrorCode.FILING_TABLE_GONE, ErrorCode.FILING_TABLE_GONE.getMessage(),
                    new TableGoneResponse(tableId, replacement));
        }
        if (status == 422 && "INVALID_QUERY".equals(body.code())) {
            return new BusinessException(ErrorCode.INVALID_INPUT);
        }
        if (status == 422 && "DATA_VERSION_NOT_FOUND".equals(body.code())) {
            return new RetrievalVersionNotFoundException();
        }
        if ((status == 422 && "INVALID_DATA_VERSION".equals(body.code())) || status == 401 || status == 403) {
            return new BusinessException(ErrorCode.INTERNAL_SERVER_ERROR);
        }
        return unavailable();
    }

    private static void requireVersion(DatasetResponse dataset, RetrievalVersion expected) {
        if (dataset == null || !Objects.equals(dataset.dataVersionId(), expected.id())) {
            throw unavailable();
        }
    }

    private static BusinessException unavailable() {
        return new BusinessException(ErrorCode.FINANCIAL_DATA_UNAVAILABLE);
    }

    record TableRequest(RetrievalVersion dataVersion) {
    }

    /** retrieval 계정 키 목록 응답(#540). */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record MetricKeysResponse(List<MetricKeyResponse> keys) {
    }

    /** retrieval 문서 검색 요청(#539). {@code corpCode}가 없으면 본문에서 뺀다. */
    record DocumentSearchRequest(RetrievalVersion dataVersion, String asOfDate, String embed, String q, int limit,
                                 @com.fasterxml.jackson.annotation.JsonInclude(com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL) String corpCode,
                                 List<SearchDocument> documents) {
    }

    record NotesRequest(RetrievalVersion dataVersion, String rceptNo, String noteNo, String basis) {
    }

    record UnitsRequest(String docVersion) {
    }

    record UnitRequest(String docVersion, String unitId) {
    }

    record DocumentTableRequest(RetrievalVersion dataVersion, String tableId) {
    }

    record SearchRequest(RetrievalVersion dataVersion, String q, int limit) {
    }

    /** retrieval 화면 뉴스 검색 요청(#611). 검색어·회사가 없으면 본문에서 뺀다. */
    record NewsSearchRequest(RetrievalVersion dataVersion, @JsonInclude(JsonInclude.Include.NON_NULL) String q,
                             @JsonInclude(JsonInclude.Include.NON_NULL) List<String> company, int limit) {
    }

    record MetricsRequest(RetrievalVersion dataVersion, List<String> companies, List<String> metrics,
                          @JsonProperty("from") String periodFrom, @JsonProperty("to") String periodTo) {
    }

    /**
     * {@code company}는 동종사 순위에서 null일 수 있다. retrieval은 null을 '회사 없음'으로 받는다.
     * {@code asOfDate}(yyyy-MM-dd)는 분석 당시 차트(#482)에만 싣고, 없으면 본문에서 뺀다.
     */
    record ChartCall(RetrievalVersion dataVersion, @JsonInclude(JsonInclude.Include.NON_NULL) String asOfDate,
                     String kind, String company, String period, String basis, String unit) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record NotesResponse(List<FilingNoteTable> data, DatasetResponse dataset) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record UnitsResponse(List<DocumentUnit> data) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record SearchResponse(List<FilingSearchItem> data, DatasetResponse dataset) {
    }

    /** retrieval 기사 열기 응답. 원문 필드(본문·수집 기록)는 화면에 넘기지 않아 읽지 않는다. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record NewsArticleResponse(NewsDocumentResponse doc, DatasetResponse dataset) {
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    record RetrievalError(String code, String supersededBy) {
    }
}
