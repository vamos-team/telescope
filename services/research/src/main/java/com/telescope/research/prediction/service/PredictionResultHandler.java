package com.telescope.research.prediction.service;

import com.telescope.research.analysis.service.AnalysisEvidenceService;
import com.telescope.research.analysis.service.EvidenceScope;
import com.telescope.research.analysis.service.QuestionScope;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import com.telescope.research.prediction.entity.PredictionRun;
import com.telescope.research.prediction.repository.PredictionRunRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 질문 생성 작업이 끝나면 결과의 근거를 확인하고, 질문·가정마다 ID를 붙여 그 실행의 결과로 저장한다(#219).
 *
 * <ul>
 *   <li>질문({@code questions[].cite}, 근거 ID 목록): 허용 문서와 넘긴 주장의 근거({@link QuestionScope})만 인정하고
 *       나머지 근거 ID는 뺀다. 질문 근거에는 발행일이 없어, 이미 기준 시점을 확인한 근거로만 좁힌다(C9, A21).
 *       근거가 하나도 남지 않은 질문은 저장하지 않는다(근거 없는 질문이 예산 검토에 쓰이지 않게)</li>
 *   <li>애널리스트 리포트 절({@code report.sections[].cite}): 질문과 같은 규칙이다. 근거가 남지 않은 절은 뺀다(#332).
 *       리포트가 객체가 아니면 {@code null}로 바꾼다. 제목·요지는 근거 ID가 없어 고치지 않는다(숫자 확인은 ai가 한다)</li>
 *   <li>가정({@code assumptions[]}): 근거 ID가 범위 안이고 발행일이 기준 시점 이하여야 한다(C9). 아니면 그 가정을 뺀다</li>
 *   <li>남은 질문·가정에 실행 안에서 고정된 ID({@code q1}, {@code q2}…, {@code a1}…)를 붙인다(A11). 평가가 이 ID로 가리킨다</li>
 *   <li>목록 자리에 목록이 아닌 값이 오면 빈 목록으로 바꾼다(분석 결과와 같은 규칙)</li>
 * </ul>
 * 뺀 근거·가정 수는 {@code dropped_cite_count}에, {@code meta}는 그대로 결과 JSONB에 둔다.
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. DB 저장만 하고, 실패하면 예외를 던져 다시 시도하게 한다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class PredictionResultHandler implements JobResultHandler {

    private final PredictionRunRepository runRepository;
    private final AnalysisEvidenceService analysisEvidence;

    /** 질문 생성 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.PREDICTION;
    }

    /**
     * 작업에 연결된 질문 생성 실행을 찾아 근거를 확인한 결과를 저장한다. 결과에 {@code questions}·{@code assumptions}가
     * 없으면 받은 그대로 저장한다(실제 모드에서는 job-shell이 이런 결과를 실패로 막는다).
     *
     * @throws IllegalStateException 작업에 연결된 실행이 없거나 이미 결과가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        PredictionRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 질문 생성 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = PredictionJson.tree(result == null ? Map.of() : result);
        int dropped = 0;
        if (tree instanceof ObjectNode root && (root.has("questions") || root.has("assumptions"))) {
            EvidenceScope scope = analysisEvidence.evidenceScope(run.getAnalysisRunId());
            QuestionScope questionScope = analysisEvidence.questionScope(run.getAnalysisRunId(),
                    selectedClaimIds(run.getSelectedClaimIds()));
            dropped += checkQuestions(root, questionScope, jobId);
            dropped += checkReport(root, questionScope, jobId);
            dropped += checkAssumptions(root, scope, run.getAsOfDate(), jobId);
            assignIds(root.get("questions"), "q");
            assignIds(root.get("assumptions"), "a");
        } else {
            log.warn("질문 생성 결과에 questions·assumptions가 없어 근거 확인 없이 저장한다: jobId={}", jobId);
        }
        run.complete(PredictionJson.write(tree), dropped);
        if (dropped > 0) {
            log.info("질문 생성 결과에서 범위·기준 시점 밖 근거를 뺐다: predictionRunId={}, dropped={}", run.getId(), dropped);
        }
    }

    /** 질문마다 인정하지 않는 근거 ID를 빼고, 근거가 남지 않은 질문을 뺀다. 뺀 근거 ID 수(목록이 아닌 값은 1)를 돌려준다. */
    private static int checkQuestions(ObjectNode root, QuestionScope scope, Long jobId) {
        ArrayNode questions = listOrEmpty(root, "questions", jobId);
        if (questions == null) {
            return root.has("questions") ? 1 : 0;
        }
        return filterCited(questions, scope, jobId);
    }

    /**
     * 애널리스트 리포트의 절마다 인정하지 않는 근거 ID를 빼고, 근거가 남지 않은 절을 뺀다(#332). 리포트가 없으면 0이다.
     * 리포트가 객체가 아니면 {@code null}로 바꾸고 1로 센다. 뺀 근거 ID 수(목록이 아닌 값은 1)를 돌려준다.
     */
    private static int checkReport(ObjectNode root, QuestionScope scope, Long jobId) {
        JsonNode node = root.get("report");
        if (node == null || node.isNull()) {
            return 0;
        }
        if (!(node instanceof ObjectNode report)) {
            log.warn("질문 생성 결과의 report가 객체가 아니어서 비웠다: jobId={}, type={}", jobId, node.getNodeType());
            root.putNull("report");
            return 1;
        }
        ArrayNode sections = listOrEmpty(report, "sections", jobId);
        if (sections == null) {
            return report.has("sections") ? 1 : 0;
        }
        return filterCited(sections, scope, jobId);
    }

    /**
     * 원소마다 {@code cite}(근거 ID 목록)에서 인정하지 않는 ID를 빼고, 근거가 남지 않은 원소는 뺀다. 질문과 리포트 절이 같이 쓴다.
     * 객체가 아닌 원소나 {@code cite}가 목록이 아닌 원소는 빼고 1로 센다. 뺀 근거 ID 수를 돌려준다.
     */
    private static int filterCited(ArrayNode items, QuestionScope scope, Long jobId) {
        int dropped = 0;
        for (int i = items.size() - 1; i >= 0; i--) {
            if (!(items.get(i) instanceof ObjectNode item)) {
                items.remove(i);
                dropped++;
                continue;
            }
            ArrayNode cites = listOrEmpty(item, "cite", jobId);
            if (cites == null) {
                dropped++;
                items.remove(i);
                continue;
            }
            for (int j = cites.size() - 1; j >= 0; j--) {
                JsonNode cite = cites.get(j);
                if (!cite.isString() || !scope.allows(cite.asString())) {
                    cites.remove(j);
                    dropped++;
                }
            }
            if (cites.isEmpty()) {
                items.remove(i);
            }
        }
        return dropped;
    }

    /** 범위 밖이거나 발행일이 없거나 기준 시점 뒤인 가정을 뺀다. 뺀 수(목록이 아닌 값은 1)를 돌려준다. */
    private static int checkAssumptions(ObjectNode root, EvidenceScope scope, LocalDate asOfDate, Long jobId) {
        ArrayNode assumptions = listOrEmpty(root, "assumptions", jobId);
        if (assumptions == null) {
            return root.has("assumptions") ? 1 : 0;
        }
        int dropped = 0;
        for (int i = assumptions.size() - 1; i >= 0; i--) {
            JsonNode a = assumptions.get(i);
            boolean keep = a.isObject() && a.path("cite").isString() && scope.allows(a.path("cite").asString())
                    && publishedOnOrBefore(a.get("publishedDate"), asOfDate);
            if (!keep) {
                assumptions.remove(i);
                dropped++;
            }
        }
        return dropped;
    }

    /**
     * {@code parent.field}가 목록이면 그 목록을, 없으면 {@code null}을 돌려준다. 목록이 아닌 값이면 빈 목록으로 바꾸고
     * {@code null}을 돌려준다(부르는 쪽이 1개를 뺀 것으로 센다).
     */
    private static ArrayNode listOrEmpty(ObjectNode parent, String field, Long jobId) {
        JsonNode node = parent.get(field);
        if (node instanceof ArrayNode array) {
            return array;
        }
        if (node != null) {
            log.warn("질문 생성 결과의 {}가 목록이 아니어서 비웠다: jobId={}, type={}", field, jobId, node.getNodeType());
            parent.set(field, parent.arrayNode());
        }
        return null;
    }

    private static List<String> selectedClaimIds(String json) {
        List<String> ids = new ArrayList<>();
        PredictionJson.read(json).forEach(n -> {
            if (n.isString()) {
                ids.add(n.asString());
            }
        });
        return ids;
    }

    /** 남은 원소에 순서대로 {@code prefix}1, 2…를 붙인다. ai가 준 {@code id}는 덮어쓴다. */
    private static void assignIds(JsonNode list, String prefix) {
        if (!(list instanceof ArrayNode array)) {
            return;
        }
        for (int i = 0; i < array.size(); i++) {
            if (array.get(i) instanceof ObjectNode item) {
                item.put("id", prefix + (i + 1));
            }
        }
    }

    private static boolean publishedOnOrBefore(JsonNode publishedDate, LocalDate asOfDate) {
        if (publishedDate == null || !publishedDate.isString()) {
            return false;
        }
        try {
            return !LocalDate.parse(publishedDate.asString()).isAfter(asOfDate);
        } catch (DateTimeParseException e) {
            return false;
        }
    }
}
