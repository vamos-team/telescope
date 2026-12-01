package com.telescope.research.analysis.service;

import com.telescope.research.analysis.entity.AnalysisRun;
import com.telescope.research.analysis.entity.AnalysisRunDocument;
import com.telescope.research.analysis.repository.AnalysisRunDocumentRepository;
import com.telescope.research.analysis.repository.AnalysisRunRepository;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.Map;
import java.util.function.Predicate;

/**
 * 분석 작업이 끝나면 결과의 근거를 확인하고 그 실행의 결과로 저장한다(ai-contract 2.14 "research가 저장할 때 하는 일").
 *
 * <p>근거({@code review.claims[].evidence[]}, {@code review.insights[].facts[]})마다 둘을 확인하고, 하나라도 맞지 않으면
 * 그 근거만 빼고 뺀 개수를 남긴다.
 * <ul>
 *   <li>범위(C6·C10): 시작할 때 저장한 캔버스 상태와 허용 문서로 판단한다({@link EvidenceScope})</li>
 *   <li>기준 시점(C9): {@code publishedDate}가 있고 기준 시점 이하여야 한다</li>
 * </ul>
 * 사실도 근거와 같이 {@code cite}와 {@code publishedDate}가 있어야 한다. agent가 사실을 코드로 계산하며 근거 줄의
 * {@code cite}·발행일을 늘 붙이므로(여러 공시를 섞으면 발행일이 가장 늦은 근거), 없으면 계약 밖 결과로 보고 뺀다
 * (analysis.md A16). 판정({@code verdict})과 정리 글({@code note}), {@code meta} 등 나머지는 고치지 않는다.
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. DB 저장만 하고, 실패하면 예외를 던져
 * 완료 확정까지 함께 되돌린다(다음 조회에서 재시도).
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class AnalysisResultHandler implements JobResultHandler {

    private final AnalysisRunRepository runRepository;
    private final AnalysisRunDocumentRepository runDocumentRepository;

    /** 분석 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.ANALYSIS;
    }

    /**
     * 작업에 연결된 분석 실행을 찾아 근거를 확인한 결과를 저장한다. 결과에 {@code review}가 없으면 받은 그대로 저장한다
     * (실제 모드에서는 job-shell이 이런 결과를 실패로 막는다).
     *
     * @throws IllegalStateException 작업에 연결된 분석 실행이 없거나 이미 결과가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        AnalysisRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 분석 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = AnalysisJson.tree(result == null ? Map.of() : result);
        int dropped = 0;
        if (tree instanceof ObjectNode root && root.get("review") instanceof ObjectNode review) {
            EvidenceScope scope = EvidenceScope.of(AnalysisJson.read(run.getCanvasSnapshot()).path("cards"),
                    runDocumentRepository.findByAnalysisRunId(run.getId()).stream()
                            .map(AnalysisRunDocument::getDocumentVersionId).toList());
            Predicate<JsonNode> keep = e -> scope.allows(text(e.get("cite")))
                    && publishedOnOrBefore(e.get("publishedDate"), run.getAsOfDate());
            // 목록 자리에 목록이 아닌 값이 오면(계약 위반) 근거를 확인할 수 없으므로 빈 목록으로 바꾸고 뺀 개수에 더한다
            dropped += filterList(review, "claims", item -> false, jobId);
            dropped += filterList(review, "insights", item -> false, jobId);
            for (JsonNode claim : review.path("claims")) {
                if (claim instanceof ObjectNode c) {
                    dropped += filterList(c, "evidence", keep.negate(), jobId);
                }
            }
            for (JsonNode insight : review.path("insights")) {
                if (insight instanceof ObjectNode i) {
                    dropped += filterList(i, "facts", keep.negate(), jobId);
                }
            }
        } else {
            log.warn("분석 결과에 review가 없어 근거 확인 없이 저장한다: jobId={}", jobId);
        }
        run.complete(AnalysisJson.write(tree), dropped);
        if (dropped > 0) {
            log.info("분석 결과에서 범위·기준 시점 밖 근거를 뺐다: analysisRunId={}, dropped={}", run.getId(), dropped);
        }
    }

    /**
     * {@code parent.field} 목록에서 조건에 맞는 원소를 지우고 지운 개수를 돌려준다. 필드가 없거나 {@code null}이면 0.
     * 목록이 아닌 값(객체·문자열 등)이면 그 안을 확인할 수 없어 빈 목록으로 바꾸고 1을 돌려준다. 확인하지 않은 근거가
     * 저장되지 않게 하려는 것이다(job-shell은 {@code review}가 객체인지만 본다).
     */
    private static int filterList(ObjectNode parent, String field, Predicate<JsonNode> drop, Long jobId) {
        JsonNode node = parent.get(field);
        if (node == null || node.isNull()) {
            return 0;
        }
        if (!(node instanceof ArrayNode array)) {
            log.warn("분석 결과의 {}가 목록이 아니어서 비웠다: jobId={}, type={}", field, jobId, node.getNodeType());
            parent.set(field, parent.arrayNode());
            return 1;
        }
        int removed = 0;
        for (int i = array.size() - 1; i >= 0; i--) {
            if (drop.test(array.get(i))) {
                array.remove(i);
                removed++;
            }
        }
        return removed;
    }

    /** 발행일이 있고 기준 시점 이하인지. 형식이 틀리면 없는 것으로 본다. */
    private static boolean publishedOnOrBefore(JsonNode publishedDate, LocalDate asOfDate) {
        String value = text(publishedDate);
        if (value == null) {
            return false;
        }
        try {
            return !LocalDate.parse(value).isAfter(asOfDate);
        } catch (DateTimeParseException e) {
            return false;
        }
    }

    private static String text(JsonNode node) {
        return node != null && node.isString() ? node.asString() : null;
    }
}
