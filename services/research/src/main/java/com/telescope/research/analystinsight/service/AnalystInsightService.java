package com.telescope.research.analystinsight.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.analystinsight.dto.AnalystInsightResponse;
import com.telescope.research.analystinsight.dto.AnalystInsightStarted;
import com.telescope.research.analystinsight.dto.AnalystInsightStatus;
import com.telescope.research.analystinsight.entity.AnalystInsightRun;
import com.telescope.research.analystinsight.repository.AnalystInsightRunRepository;
import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.service.DataSyncService;
import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.infra.python.AgentCompany;
import com.telescope.research.infra.python.AllowedDocument;
import com.telescope.research.infra.python.AnalystInsightRequest;
import com.telescope.research.infra.python.DataVersionRef;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.entity.JobStatus;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import com.telescope.research.summary.service.SummaryJson;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.stream.IntStream;

/**
 * 둘러보기 연간 애널리스트 Agent(#669, docs/backend/analyst-view.md 4장, api-spec.md 7.11).
 *
 * <p>캔버스 애널리스트 Agent와 달리 고른 카드가 없다. 회사·연도마다 기준 시점(그해 12월 31일)과 그 판의 그 회사 공용 문서 중
 * 기준 시점 이전 발행 문서를 서버가 정해 실행한다. 새 판이 활성화되면 배치({@link AnalystInsightBatch})가, 필요하면 관리자가
 * 켜진 상장사 × 연도를 만든다. 둘러보기는 저장된 결과만 읽는다. 결과는 {@link AnalystInsightResultHandler}가 다시 확인해 저장한다.
 */
@Slf4j
@Service
@EnableConfigurationProperties(AnalystInsightProperties.class)
public class AnalystInsightService {

    /** 설정이 없을 때 만들 연도 수(올해 직전 연도부터 거꾸로). */
    static final int DEFAULT_YEARS = 5;

    private final AnalystInsightRunRepository runRepository;
    private final DataSyncService dataSyncService;
    private final DocumentService documentService;
    private final JobService jobService;
    private final TransactionTemplate tx;
    private final AnalystInsightProperties properties;
    private final Clock clock;
    /** 대상 회사(켜진 상장사, 애널리스트 Agent와 같음, #899). */
    private final CompanyCatalog companies;

    public AnalystInsightService(AnalystInsightRunRepository runRepository, DataSyncService dataSyncService,
                                 DocumentService documentService, JobService jobService, TransactionTemplate tx,
                                 AnalystInsightProperties properties, Clock clock, CompanyCatalog companies) {
        this.runRepository = runRepository;
        this.dataSyncService = dataSyncService;
        this.documentService = documentService;
        this.jobService = jobService;
        this.tx = tx;
        this.properties = properties;
        this.clock = clock;
        this.companies = companies;
    }

    /** 만들 연도. 설정이 있으면 그 값, 없으면 올해 직전 {@value #DEFAULT_YEARS}개 연도(오래된 순). */
    public List<Integer> years() {
        if (properties.years() != null && !properties.years().isEmpty()) {
            return List.copyOf(properties.years());
        }
        int last = LocalDate.now(clock).getYear() - 1;
        return IntStream.rangeClosed(last - DEFAULT_YEARS + 1, last).boxed().toList();
    }

    /**
     * 관리자 실행. 지금 활성 판으로 고른 회사·연도(비우면 전체)의 결과를 만든다. 같은 회사·연도·판으로 진행 중이거나 성공한 실행이
     * 있으면 건너뛴다.
     *
     * @return 새로 시작한 실행(건너뛴 것은 없다)
     * @throws BusinessException 회사가 켜진 상장사 밖이거나 연도가 설정 밖이면 {@code C001}, 활성 판이 없으면 {@code P005}
     */
    public List<AnalystInsightStarted> generateByAdmin(Long adminId, String company, Integer year) {
        List<String> targets = company == null || company.isBlank() ? companies.listedShortNames()
                : List.of(requireCompany(company));
        List<Integer> years = year == null ? years() : List.of(requireYear(year));
        DataVersion version = dataSyncService.activeVersion()
                .orElseThrow(() -> new BusinessException(ErrorCode.ANALYST_VIEW_NO_DATA_VERSION));
        return generate(version, targets, years, AnalystInsightRun.SOURCE_ADMIN, adminId);
    }

    /**
     * 새로 활성화된 판으로 켜진 상장사 × 연도의 결과를 만든다(적재 뒤 배치). 그 판이 이미 활성 판이 아니면(그 사이 다른 판으로 바뀜)
     * 만들지 않는다.
     */
    public List<AnalystInsightStarted> generateForActivated(Long dataVersionId) {
        Optional<DataVersion> active = dataSyncService.activeVersion();
        if (active.isEmpty() || !active.get().getId().equals(dataVersionId)) {
            log.info("활성 판이 바뀌어 연간 애널리스트 Agent 배치를 건너뛴다: requested={}, active={}",
                    dataVersionId, active.map(DataVersion::getId).orElse(null));
            return List.of();
        }
        return generate(active.get(), companies.listedShortNames(), years(), AnalystInsightRun.SOURCE_BATCH, null);
    }

    /**
     * 회사·연도의 결과를 돌려준다. 로그인한 사용자 모두가 본다(공용 자료만 쓴 결과다). 지금 활성 판으로 만든 실행만 본다.
     *
     * @throws BusinessException 회사가 켜진 상장사 밖이거나 연도가 설정 밖이면 {@code C001}
     */
    public AnalystInsightResponse get(String company, Integer year) {
        String c = requireCompany(company);
        int y = requireYear(year);
        LocalDate asOfDate = LocalDate.of(y, 12, 31);
        Optional<DataVersion> active = dataSyncService.activeVersion();
        if (active.isEmpty()) {
            return none(c, y, asOfDate, null);
        }
        List<AnalystInsightRun> runs = runRepository.findByCompanyAndYearAndDataVersionIdOrderByIdDesc(c, y,
                active.get().getId());
        if (runs.isEmpty()) {
            return none(c, y, asOfDate, active.get().getId());
        }
        Optional<AnalystInsightRun> ready = runs.stream().filter(r -> r.getResult() != null).findFirst();
        if (ready.isPresent()) {
            return response(ready.get(), AnalystInsightStatus.READY, null);
        }
        Map<Long, JobResponse> jobs = jobService.peek(runs.stream().map(AnalystInsightRun::getJobId).toList());
        Optional<AnalystInsightRun> running = runs.stream()
                .filter(r -> jobs.get(r.getJobId()) != null && !isFinished(jobs.get(r.getJobId()).status()))
                .findFirst();
        if (running.isPresent()) {
            return response(running.get(), AnalystInsightStatus.PENDING, null);
        }
        AnalystInsightRun last = runs.get(0);
        JobResponse job = jobs.get(last.getJobId());
        return response(last, AnalystInsightStatus.FAILED, job == null ? null : job.errorMessage());
    }

    private List<AnalystInsightStarted> generate(DataVersion version, List<String> companies, List<Integer> years,
                                                 String source, Long requestedBy) {
        DataVersionRef ref = new DataVersionRef(version.getId(), version.getFilePath(), version.getEmbed());
        List<AnalystInsightStarted> started = new ArrayList<>();
        for (int year : years) {
            LocalDate asOfDate = LocalDate.of(year, 12, 31);
            List<AnalysisDocument> publicDocuments = documentService.publicDocuments(version.getId(), asOfDate);
            for (String company : companies) {
                List<AnalysisDocument> documents = publicDocuments.stream()
                        .filter(d -> company.equals(d.company())).toList();
                AnalystInsightStarted one = tx.execute(status -> startOne(company, year, asOfDate, ref, documents,
                        source, requestedBy));
                if (one != null) {
                    started.add(one);
                }
            }
        }
        // 저장이 모두 커밋된 뒤 보낸다. 보내지 못한 작업은 대기로 남고 다음 조회·주기 갱신 때 다시 보낸다(#64)
        started.forEach(s -> jobService.send(s.jobId()));
        log.info("연간 애널리스트 Agent 실행을 만들었다: source={}, dataVersionId={}, started={}",
                source, version.getId(), started.size());
        return started;
    }

    /** 한 회사·연도를 시작한다. 진행 중이거나 성공한 실행이 있으면 {@code null}. 같은 키는 잠금으로 한 줄로 세운다. */
    private AnalystInsightStarted startOne(String company, int year, LocalDate asOfDate, DataVersionRef version,
                                           List<AnalysisDocument> documents, String source, Long requestedBy) {
        runRepository.lockStart(company + ":" + year + ":" + version.id());
        List<AnalystInsightRun> existing = runRepository.findByCompanyAndYearAndDataVersionIdOrderByIdDesc(company,
                year, version.id());
        if (existing.stream().anyMatch(r -> r.getResult() != null)) {
            return null;
        }
        if (!existing.isEmpty()) {
            Map<Long, JobResponse> jobs = jobService.peek(existing.stream().map(AnalystInsightRun::getJobId).toList());
            if (existing.stream().anyMatch(r -> jobs.get(r.getJobId()) != null
                    && !isFinished(jobs.get(r.getJobId()).status()))) {
                return null;
            }
        }
        Long jobId = jobService.create(JobType.ANALYST_INSIGHT).getId();
        AnalystInsightRun run = runRepository.save(AnalystInsightRun.start(company, year, asOfDate, version.id(),
                SummaryJson.write(documents.stream().map(AnalystInsightService::allowedJson).toList()), jobId, source,
                requestedBy));
        jobService.queueStartRequest(jobId, new AnalystInsightRequest(run.getId().toString(), asOfDate, company, year,
                version, documents.stream().map(AnalystInsightService::allowed).toList(), AgentCompany.of(companies)));
        return new AnalystInsightStarted(run.getId(), jobId, company, year);
    }

    private String requireCompany(String company) {
        String c = company == null ? "" : company.strip();
        List<String> listed = companies.listedShortNames();
        if (!listed.contains(c)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "회사는 " + String.join(", ", listed) + " 중 하나여야 합니다.");
        }
        return c;
    }

    private int requireYear(Integer year) {
        List<Integer> years = years();
        if (year == null || !years.contains(year)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT,
                    "연도는 " + years.get(0) + "~" + years.get(years.size() - 1) + " 중 하나여야 합니다.");
        }
        return year;
    }

    private static boolean isFinished(JobStatus status) {
        return status == JobStatus.SUCCEEDED || status == JobStatus.FAILED;
    }

    private static AnalystInsightResponse none(String company, int year, LocalDate asOfDate, Long dataVersionId) {
        return new AnalystInsightResponse(company, year, AnalystInsightStatus.NONE, null, null, asOfDate, dataVersionId,
                null, null, null, null);
    }

    private static AnalystInsightResponse response(AnalystInsightRun run, AnalystInsightStatus status,
                                                   String errorMessage) {
        boolean ready = status == AnalystInsightStatus.READY;
        return new AnalystInsightResponse(run.getCompany(), run.getYear(), status, run.getId(), run.getJobId(),
                run.getAsOfDate(), run.getDataVersionId(), errorMessage, run.getCreatedAt(),
                ready ? run.getDroppedCiteCount() : null,
                ready ? SummaryJson.plain(SummaryJson.read(run.getResult())) : null);
    }

    /** 저장 때 문서 cite를 확인할 허용 문서 한 건(정리·애널리스트 Agent와 같은 모양). */
    private static Map<String, Object> allowedJson(AnalysisDocument d) {
        Map<String, Object> json = new LinkedHashMap<>();
        json.put("documentId", d.documentId().toString());
        json.put("documentVersionId", d.documentVersionId().toString());
        json.put("publishedDate", d.publishedDate() == null ? null : d.publishedDate().toString());
        return json;
    }

    private static AllowedDocument allowed(AnalysisDocument d) {
        return new AllowedDocument(d.documentId().toString(), d.documentVersionId().toString(),
                AllowedDocument.Role.EVIDENCE, d.company(), Objects.requireNonNull(d.publishedDate()), d.docVersion());
    }
}
