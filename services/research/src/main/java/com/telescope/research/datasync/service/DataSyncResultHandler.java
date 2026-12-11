package com.telescope.research.datasync.service;

import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.company.service.CompanyIrLinkService;
import com.telescope.research.datasync.dto.DataSyncWarnings;
import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.entity.DataVersion;
import com.telescope.research.datasync.entity.DataVersionDocument;
import com.telescope.research.datasync.event.DataVersionActivated;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.datasync.repository.DataVersionDocumentRepository;
import com.telescope.research.datasync.repository.DataVersionRepository;
import com.telescope.research.document.service.PublicDocumentRegistrar;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * 적재 작업이 끝나면 만든 DuckDB 파일로 새 판을 켜고, 같은 배치가 적재한 공용 문서를 그 판에 묶는다(#63, #288).
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. 이전 판 끄기, 새 판 켜기, 공용 문서 등록과 판별 문서 목록이
 * 그 트랜잭션에 함께 들어가므로 하나만 되는 일이 없다. 결과에 파일 위치가 없거나 문서 목록이 계약과 다르면 예외를 던져
 * 완료하지 않는다(다음 확인에서 재시도, 한도에 닿으면 실패). 확인은 쓰기 전에 모두 끝낸다.
 *
 * <p>공시·IR 적재가 통째로 실패했고 지금 판에 공시·IR이 있으면 판을 바꾸지 않는다(#339, datasync.md S20).
 * 단계별 입력이 모두 기준 판과 같아 워커가 "변경 없음"을 돌려주면 판을 바꾸지 않는다(#487, S22).
 * 문서 단계만 건너뛰었으면 기준 판의 문서 목록과 임베딩 모델을 새 판에 옮긴다(S22).
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DataSyncResultHandler implements JobResultHandler {

    /** 공용 문서 적재(대체 루프·원문 표·잠정실적 글 포함)를 묶은 단계 이름. ai와 맞춘 지문 단계 이름이다. */
    private static final String DOCUMENTS_STAGE = "documents";

    private final DataSyncRunRepository runRepository;
    private final DataVersionRepository versionRepository;
    private final DataVersionDocumentRepository versionDocumentRepository;
    private final PublicDocumentRegistrar publicDocumentRegistrar;
    /** 적재 결과의 DART 고유번호를 회사 이름으로 바꾼다(꺼진 회사 포함, #899). */
    private final CompanyCatalog companies;
    /** 링크별 IR 수집 결과를 링크 표에 남긴다(#945). */
    private final CompanyIrLinkService irLinks;
    private final ApplicationEventPublisher events;

    /** 데이터 적재 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.DATA_SYNC;
    }

    /**
     * 작업에 연결된 실행을 찾아, 이전 활성 판을 끄고 새 판을 켠다. 준비된 공용 문서는 등록해 새 판의 문서 목록에 넣는다.
     *
     * @throws IllegalStateException    실행이 없거나 결과에 DuckDB 파일 위치({@code duckdbPath})가 없을 때
     * @throws IllegalArgumentException 경고·문서 목록이 계약과 다를 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        DataSyncRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 적재 실행이 없습니다: jobId=" + jobId));
        if (result instanceof Map<?, ?> collectedResult) {
            // 판을 바꾸든 안 바꾸든 수집은 끝났으므로 링크별 결과를 먼저 남긴다(#945)
            irLinks.recordResults(run.getId(), run.getCreatedAt(), collectedResult.get("collected"));
        }
        if (result instanceof Map<?, ?> unchanged && Boolean.TRUE.equals(unchanged.get("unchanged"))) {
            keepUnchanged(run, unchanged);
            return;
        }
        if (!(result instanceof Map<?, ?> map) || !(map.get("duckdbPath") instanceof String path) || path.isBlank()) {
            throw new IllegalStateException("적재 결과에 DuckDB 파일 위치가 없습니다: jobId=" + jobId);
        }
        String fingerprints = DataSyncJson.fingerprintsJson(map.get("stageFingerprints"));
        DataSyncDocuments documents = DataSyncDocuments.from(map, companies.namesByCorpCode());
        if (documentsSkipped(map)) {
            activateCarryingDocuments(run, path, fingerprints, documents, map);
            return;
        }
        Optional<DataVersion> current = versionRepository.findByActiveTrue();
        boolean keepCurrent = current.isPresent()
                && publicDocumentRegistrar.wouldLoseFilings(current.get().getId(), documents.ready());
        String warnings = DataSyncJson.warningsFrom(map, documents.notReady(),
                keepCurrent ? DataSyncWarnings.KEPT_DOCUMENTS_FAILED : null);
        // 문서 일부만 실패하면 유효한 재무 판을 켠다. 경고·문서 목록 저장과 판 전환은 같은 트랜잭션이다.
        run.recordWarnings(warnings);
        run.recordDocuments(DataSyncJson.documentsJson(documents.history()));
        run.recordReport(DataSyncJson.reportJson(map));
        if (keepCurrent) {
            log.warn("공시·IR 적재가 모두 실패해 지금 판을 유지한다: runId={}, dataVersionId={}", run.getId(), current.get().getId());
            return;
        }
        // 활성 판은 하나뿐이라(부분 유일 색인) 끄기를 먼저 DB에 보낸다. Hibernate는 한 번에 보낼 때 추가를 수정보다 먼저 한다
        current.ifPresent(previous -> {
            previous.deactivate();
            versionRepository.saveAndFlush(previous);
        });
        DataVersion version = versionRepository.save(DataVersion.activeOf(run.getId(), path, documents.embed(), fingerprints));
        versionDocumentRepository.saveAll(publicDocumentRegistrar.register(jobId, documents.ready()).stream()
                .map(d -> DataVersionDocument.of(version.getId(), d.documentVersionId(), d.validTo()))
                .toList());
        // 커밋된 뒤 판에 기대는 결과(둘러보기 연간 애널리스트 Agent, #669)를 만든다
        events.publishEvent(new DataVersionActivated(version.getId()));
    }

    /**
     * 단계별 입력이 모두 기준 판과 같아 워커가 새 판을 만들지 않았다(#487, datasync.md S22). 판을 바꾸지 않고 실행을 성공으로
     * 남긴다. 결과가 이 실행의 기준 판과 같다는 것이 확인돼야 하고, 아니면 예외로 완료하지 않는다(다른 판을 유지하지 않게).
     *
     * @throws IllegalStateException 강제로 다시 만들라고 한 실행이거나, 결과의 기준 판이 실행의 기준 판·지금 활성 판과 다를 때
     */
    private void keepUnchanged(DataSyncRun run, Map<?, ?> result) {
        Long basedOn = result.get("basedOnDataVersionId") instanceof Number n ? n.longValue() : null;
        Long current = versionRepository.findByActiveTrue().map(DataVersion::getId).orElse(null);
        if (run.isForceRebuild() || basedOn == null || !basedOn.equals(run.getBaseDataVersionId())
                || !basedOn.equals(current)) {
            throw new IllegalStateException("변경 없음 결과가 실행의 기준 판과 맞지 않습니다: runId=" + run.getId()
                    + ", basedOn=" + basedOn + ", base=" + run.getBaseDataVersionId() + ", active=" + current
                    + ", force=" + run.isForceRebuild());
        }
        run.recordWarnings(DataSyncJson.warningsFrom(result, List.of(), DataSyncWarnings.KEPT_UNCHANGED));
        run.recordDocuments(DataSyncJson.documentsJson(List.of()));
        run.recordReport(DataSyncJson.reportJson(result));
        log.info("단계별 입력이 모두 같아 지금 판을 유지한다: runId={}, dataVersionId={}", run.getId(), current);
    }

    /** 워커가 문서 단계를 건너뛰었는지({@code stages.documents == "skipped"}, #487·#488). */
    private static boolean documentsSkipped(Map<?, ?> result) {
        return result.get("stages") instanceof Map<?, ?> stages && "skipped".equals(stages.get(DOCUMENTS_STAGE));
    }

    /**
     * 문서는 바뀌지 않고 재무 판 등 다른 단계만 바뀌었다(datasync.md S22). 워커는 이전 문서 목록을 모르므로
     * {@code documentList}·{@code embed}를 비워 보내고, 기준 판의 문서 목록과 임베딩 모델을 새 판에 그대로 옮긴다.
     * 문서가 그대로이므로 공시·IR이 모두 실패했다는 판단(S20)은 하지 않는다.
     *
     * @throws IllegalStateException 기준 판이 없거나 지금 활성 판이 아니거나 다시 만들기 실행일 때, 또는 건너뛰었다면서
     *                               문서 목록을 보냈을 때(옮길 목록과 받은 목록이 섞이지 않게)
     */
    private void activateCarryingDocuments(DataSyncRun run, String path, String fingerprints, DataSyncDocuments documents,
                                           Map<?, ?> result) {
        Long base = run.getBaseDataVersionId();
        Optional<DataVersion> current = versionRepository.findByActiveTrue();
        if (run.isForceRebuild() || base == null || current.isEmpty() || !base.equals(current.get().getId())) {
            throw new IllegalStateException("문서 단계를 건너뛴 결과가 실행의 기준 판과 맞지 않습니다: runId=" + run.getId()
                    + ", base=" + base + ", active=" + current.map(DataVersion::getId).orElse(null)
                    + ", force=" + run.isForceRebuild());
        }
        if (!documents.ready().isEmpty() || !documents.notReady().isEmpty()) {
            throw new IllegalStateException("문서 단계를 건너뛰었는데 문서 목록이 왔습니다: runId=" + run.getId());
        }
        DataVersion previous = current.get();
        List<DataVersionDocument> carried = versionDocumentRepository.findByDataVersionId(previous.getId());
        run.recordWarnings(DataSyncJson.warningsFrom(result, List.of(), null));
        run.recordDocuments(DataSyncJson.documentsJson(List.of()));
        run.recordReport(DataSyncJson.reportJson(result));
        previous.deactivate();
        versionRepository.saveAndFlush(previous);
        DataVersion version = versionRepository.save(
                DataVersion.activeOf(run.getId(), path, previous.getEmbed(), fingerprints));
        versionDocumentRepository.saveAll(carried.stream()
                .map(d -> DataVersionDocument.of(version.getId(), d.getDocumentVersionId(), d.getValidTo()))
                .toList());
        log.info("문서 단계를 건너뛰어 기준 판의 문서 목록을 새 판에 옮겼다: runId={}, from={}, to={}, documents={}",
                run.getId(), previous.getId(), version.getId(), carried.size());
        events.publishEvent(new DataVersionActivated(version.getId()));
    }
}
