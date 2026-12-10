package com.telescope.research.document.service;

import com.telescope.research.document.dto.AnalysisDocument;
import com.telescope.research.document.dto.DocumentResponse;
import com.telescope.research.document.dto.DocumentUploadCommand;
import com.telescope.research.document.dto.DocumentUploadResponse;
import com.telescope.research.document.dto.UploadRejection;
import com.telescope.research.document.entity.Document;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentPreparationResultRepository;
import com.telescope.research.document.repository.DocumentRepository;
import com.telescope.research.document.repository.DocumentSummaryRepository;
import com.telescope.research.document.repository.DocumentVersionRepository;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.infra.python.AiCallFailedException;
import com.telescope.research.infra.python.DocumentPreparationRequest;
import com.telescope.research.infra.python.PythonAiClient;
import com.telescope.research.infra.storage.FileStorage;
import com.telescope.research.job.entity.Job;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.util.StringUtils;

import java.io.InputStream;
import java.time.Clock;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Supplier;
import java.util.stream.Collectors;

/**
 * 사용자 문서 업로드와 문서 조회. 설계와 결정 이유는 {@code docs/backend/document.md}.
 *
 * <p>업로드 순서({@code job.md} 3.3 "다른 도메인이 작업을 시작하는 순서"를 따른다):
 * <ol>
 *   <li>입력·캔버스 편집 권한 확인</li>
 *   <li>원본을 {@link FileStorage}에 저장 (트랜잭션 밖)</li>
 *   <li>한 트랜잭션: {@code Job}(QUEUED) + {@link Document} + {@link DocumentVersion}. 실패하면 올린 파일을 지운다</li>
 *   <li>ai 자료 준비 시작 (트랜잭션 밖). 성공하면 {@code markStarted}, 실패하면 {@code markFailed}(자동 재시도 없음)</li>
 * </ol>
 * 파싱 결과는 작업이 끝날 때 {@link DocumentPreparationResultHandler}가 저장한다(#63).
 */
@Slf4j
@Service
@RequiredArgsConstructor
@EnableConfigurationProperties(DocumentUploadProperties.class)
public class DocumentService {

    /** 업로드 문서를 화면에 보일 때의 종류 값. */
    static final String UPLOAD_KIND = "internal";
    /** ai 시작이 예상하지 못한 오류로 실패했을 때 작업에 남기는 사유. 사용자에게 보인다. */
    static final String START_FAILED_MESSAGE = "ai 서비스에 작업을 시작하지 못했습니다.";
    private static final int TITLE_MAX = 255;

    private final DocumentRepository documentRepository;
    private final DocumentVersionRepository versionRepository;
    private final DocumentPreparationResultRepository resultRepository;
    private final DocumentSummaryRepository summaryRepository;
    private final CanvasClient canvasAccess;
    private final FileStorage fileStorage;
    private final PythonAiClient aiClient;
    private final JobService jobService;
    private final TransactionTemplate tx;
    private final Clock clock;
    private final DocumentUploadProperties properties;

    /**
     * 캔버스에 파일 하나를 올리고 자료 준비 작업을 시작한다.
     *
     * <p>ai 시작이 실패해도 문서와 작업은 남고 작업이 {@code FAILED}가 된다. 응답은 그대로 {@code 202}이며
     * 화면은 폴링으로 실패를 본다.
     *
     * @param userId  올린 사용자
     * @param command 캔버스·회사·발행일·파일명·크기
     * @param content 파일 내용. 이 메서드가 다 읽는다
     * @throws BusinessException 필수 값이 없으면 {@code C001}, 형식·회사가 맞지 않으면 {@code D001}(data.reason),
     *                           캔버스가 없으면 {@code C002}, 볼 권한이 없으면 {@code K001}, 편집 권한이 없으면 {@code K002}
     */
    public DocumentUploadResponse upload(Long userId, DocumentUploadCommand command, InputStream content) {
        String title = validate(command);
        String company = properties.company(command.company())
                .orElseThrow(() -> rejected("업로드할 수 없는 회사입니다. 고를 수 있는 회사: "
                        + String.join(", ", properties.companies()), UploadRejection.company()));
        canvasAccess.requireEdit(command.canvasId(), userId);

        String key = fileStorage.store(command.originalFilename(), content);
        LocalDate publishedDate = command.publishedDate() != null ? command.publishedDate() : LocalDate.now(clock);
        Saved saved = saveOrDeleteFile(key, () -> {
            Job job = jobService.create(JobType.DOCUMENT_PREPARATION);
            Document document = documentRepository.save(Document.upload(company, title));
            DocumentVersion version = versionRepository.save(DocumentVersion.upload(
                    document, job.getId(), userId, command.canvasId(), publishedDate, key));
            return new Saved(job.getId(), document.getId(), version.getId());
        });

        startPreparation(saved, key, title, publishedDate);
        return new DocumentUploadResponse(saved.jobId(), List.of(saved.documentId()));
    }

    /**
     * 문서 하나를 카드 데이터로 돌려준다. 업로드 문서는 그 캔버스를 볼 수 있는 사람(소유자·편집·보기)만 본다.
     * 자료 준비가 끝나기 전이면 요약·수치·태그가 비어 있다.
     *
     * @throws BusinessException 문서나 캔버스가 없으면 {@code C002}, 권한이 없으면 {@code K001}
     */
    @Transactional(readOnly = true)
    public DocumentResponse get(Long userId, Long documentId) {
        Document document = documentRepository.findById(documentId).orElseThrow(() -> notFound(documentId));
        DocumentVersion version = viewableVersion(userId, documentId);
        if (!version.isUploaded()) {
            return DocumentResponse.publicOf(version, summaryRepository
                    .findFirstByDocumentVersionIdOrderByIdDesc(version.getId())
                    .orElse(null));
        }
        Map<String, Object> result = resultRepository.findByDocumentVersionId(version.getId())
                .map(r -> DocumentJson.readMap(r.getResult()))
                .orElse(Map.of());
        String summary = result.get("summary") instanceof String s ? s : null;
        // 요약 버전은 요약이 있을 때만 쓴다. 요약 없이 버전만 온 결과는 job-shell이 이미 버전을 지우지만(#785),
        // 그 전에 저장된 결과를 대비해 여기서도 짝을 맞춘다.
        String summaryVersion = summary != null && result.get("summaryVersion") instanceof String v ? v : null;
        return new DocumentResponse(
                document.getId(),
                UPLOAD_KIND,
                document.getCompany(),
                document.getTitle(),
                version.getSource(),
                version.getPublishedDate(),
                summary,
                summaryVersion,
                listOf(result.get("figures")),
                listOf(result.get("tags")),
                "",
                true,
                null);
    }

    /**
     * 공용 문서의 내용 버전({@code 문서 키@지문}). 원문을 조회할 때 쓴다(#436). 업로드 문서는 비어 있다.
     * 볼 수 있는 사람과 오류는 {@link #get}과 같다.
     */
    @Transactional(readOnly = true)
    public Optional<String> docVersion(Long userId, Long documentId) {
        return Optional.ofNullable(viewableVersion(userId, documentId).getDocVersion());
    }

    /** 문서의 최신 버전. 업로드 문서는 그 캔버스를 볼 수 있는지 확인한다. */
    private DocumentVersion viewableVersion(Long userId, Long documentId) {
        DocumentVersion version = versionRepository.findFirstByDocumentIdOrderByVersionNoDesc(documentId)
                .orElseThrow(() -> notFound(documentId));
        if (version.getCanvasId() != null) {
            canvasAccess.requireView(version.getCanvasId(), userId);
        }
        return version;
    }

    /**
     * 분석에 근거로 허용할 문서 버전을 고른다(ai-contract 2.14 {@code allowedDocuments}). 문서마다 가장 최근 버전 하나다.
     * <ul>
     *   <li>업로드 문서: 그 캔버스에 올렸고 기준 시점까지 발행됐고 자료 준비가 끝난 것</li>
     *   <li>공용 문서(공시·IR, #288): 고른 재무 데이터 판에 들어 있고 {@code 발행일 ≤ 기준 시점 < 종료일}인 것. 같은 배치의
     *       DuckDB 원문 표·ChromaDB 조각과 짝이 맞는다. 판이 없으면 공용 문서도 없다</li>
     * </ul>
     * 없으면 빈 목록이다(C5). 다른 범위로 되돌리지 않는다. 권한 확인은 부르는 쪽이 한다.
     *
     * @param dataVersionId 분석에 쓸 재무 데이터 판. 없으면 {@code null}
     */
    @Transactional(readOnly = true)
    public List<AnalysisDocument> analysisDocuments(Long canvasId, LocalDate asOfDate, Long dataVersionId) {
        Map<Long, AnalysisDocument> latestByDocument = new LinkedHashMap<>();
        List<DocumentVersion> candidates = new ArrayList<>(versionRepository.findPreparedForAnalysis(canvasId, asOfDate));
        if (dataVersionId != null) {
            candidates.addAll(versionRepository.findPublicForAnalysis(dataVersionId, asOfDate));
        }
        for (DocumentVersion version : candidates) {
            latestByDocument.putIfAbsent(version.getDocument().getId(), analysisDocument(version));
        }
        return List.copyOf(latestByDocument.values());
    }

    /**
     * 주어진 문서 번호 중 IR 문서(문서 종류 {@code IR})의 번호(#657). 애널리스트 의견을 시작할 때 고른 문서 카드에 IR이 있는지
     * 서버가 확인하는 데 쓴다. 없는 번호는 빠진다. 권한 확인은 부르는 쪽이 한다.
     */
    @Transactional(readOnly = true)
    public Set<Long> irDocumentIds(Collection<Long> documentIds) {
        if (documentIds.isEmpty()) {
            return Set.of();
        }
        return documentRepository.findAllById(documentIds).stream()
                .filter(d -> "IR".equals(d.getDocumentType()))
                .map(Document::getId)
                .collect(Collectors.toUnmodifiableSet());
    }

    /**
     * 판의 공용 문서(공시·IR) 중 기준 시점까지 발행된 것(#539, 공개 문서 검색). 업로드 문서는 넣지 않는다.
     * 문서마다 최근 버전 하나다. 고르는 규칙은 분석의 공용 문서와 같다({@code findPublicForAnalysis}).
     */
    @Transactional(readOnly = true)
    public List<AnalysisDocument> publicDocuments(Long dataVersionId, LocalDate asOfDate) {
        Map<Long, AnalysisDocument> latestByDocument = new LinkedHashMap<>();
        for (DocumentVersion version : versionRepository.findPublicForAnalysis(dataVersionId, asOfDate)) {
            latestByDocument.putIfAbsent(version.getDocument().getId(), analysisDocument(version));
        }
        return List.copyOf(latestByDocument.values());
    }

    /**
     * 이미 고른 문서 버전들을 분석 근거 문서 모양으로 돌려준다. 질문 생성이 바탕 분석과 같은 허용 문서를 다시 싣는 데 쓴다.
     * 없는 버전은 빠진다. 순서는 버전 번호 순이다.
     */
    @Transactional(readOnly = true)
    public List<AnalysisDocument> analysisDocumentsOf(Collection<Long> documentVersionIds) {
        if (documentVersionIds.isEmpty()) {
            return List.of();
        }
        return versionRepository.findWithDocumentByIdIn(documentVersionIds).stream()
                .sorted(Comparator.comparing(DocumentVersion::getId))
                .map(DocumentService::analysisDocument)
                .toList();
    }

    /** 문서 버전을 분석 근거 문서 모양으로 바꾼다. 공용 문서면 내용 버전이 함께 간다. */
    private static AnalysisDocument analysisDocument(DocumentVersion v) {
        return new AnalysisDocument(v.getDocument().getId(), v.getId(), v.getDocument().getCompany(), v.getPublishedDate(),
                v.getDocVersion());
    }

    /**
     * 입력을 확인하고 제목(파일명에서 확장자를 뺀 것)을 돌려준다. 회사 목록 확인은 {@link #upload}가 한다.
     * 필수 값 누락은 {@code C001}, 빈 파일·형식 불일치는 {@code D001}(FORMAT_MISMATCH).
     */
    private String validate(DocumentUploadCommand command) {
        if (command.canvasId() == null) {
            throw invalid("canvasId가 필요합니다.");
        }
        if (!StringUtils.hasText(command.company())) {
            throw invalid("company가 필요합니다.");
        }
        if (command.size() <= 0) {
            throw rejected("빈 파일은 올릴 수 없습니다.", UploadRejection.format());
        }
        String filename = command.originalFilename();
        int dot = filename == null ? -1 : filename.lastIndexOf('.');
        String extension = dot >= 0 ? filename.substring(dot + 1) : null;
        if (!properties.allows(extension)) {
            throw rejected("지원하지 않는 형식입니다(." + (extension == null ? "확장자 없음" : extension)
                    + "). 올릴 수 있는 형식: " + String.join(", ", properties.allowedExtensions()), UploadRejection.format());
        }
        String title = filename.substring(0, dot).strip();
        if (title.isEmpty()) {
            title = filename;
        }
        return title.length() > TITLE_MAX ? title.substring(0, TITLE_MAX) : title;
    }

    /** 문서·버전·작업을 한 트랜잭션으로 저장한다. 실패하면 이미 올린 파일을 지워 저장소에 고아 파일을 남기지 않는다. */
    private Saved saveOrDeleteFile(String key, Supplier<Saved> save) {
        try {
            return Objects.requireNonNull(tx.execute(status -> save.get()));
        } catch (RuntimeException e) {
            try {
                fileStorage.delete(key);
            } catch (RuntimeException deleteFailure) {
                log.error("업로드 저장 실패 뒤 파일을 지우지 못했다: key={}", key, deleteFailure);
            }
            throw e;
        }
    }

    /** ai에 자료 준비를 요청하고 결과에 따라 작업을 시작 또는 실패로 기록한다. */
    private void startPreparation(Saved saved, String key, String title, LocalDate publishedDate) {
        try {
            String externalJobId = aiClient.startDocumentPreparation(new DocumentPreparationRequest(
                    saved.documentId().toString(), saved.versionId().toString(), key, title, publishedDate)).jobId();
            jobService.markStarted(saved.jobId(), externalJobId);
        } catch (AiCallFailedException e) {
            jobService.markFailed(saved.jobId(), e.getMessage());
        } catch (RuntimeException e) {
            log.warn("자료 준비 시작 실패: jobId={}, reason={}", saved.jobId(), e.getClass().getSimpleName());
            jobService.markFailed(saved.jobId(), START_FAILED_MESSAGE);
        }
    }

    /** ai 결과의 목록 값. 목록이 아니면 빈 목록. */
    @SuppressWarnings("unchecked")
    private static List<Object> listOf(Object value) {
        return value instanceof List<?> list ? (List<Object>) list : List.of();
    }

    /** 업로드 거절. 화면은 {@code data.reason}으로 형식·회사 불일치를 나눈다. */
    private static BusinessException rejected(String message, UploadRejection reason) {
        return new BusinessException(ErrorCode.DOCUMENT_UPLOAD_REJECTED, message, reason);
    }

    private static BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_INPUT, message);
    }

    private static BusinessException notFound(Long documentId) {
        return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "ID " + documentId + "번 문서를 찾을 수 없습니다.");
    }

    /** 한 트랜잭션에서 저장한 ID들. */
    private record Saved(Long jobId, Long documentId, Long versionId) {
    }
}
