package com.telescope.research.report.service;

import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import com.telescope.research.report.entity.ReportRun;
import com.telescope.research.report.repository.ReportRunRepository;
import com.telescope.research.summary.service.SummaryJson;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 보고서 작업이 끝나면 결과를 다시 확인해 그 묶음 실행의 결과로 저장한다(#830, api-spec.md 7.12 "저장 때 재확인").
 *
 * <ul>
 *   <li>{@code schemaVersion}이 1이고 {@code report}·{@code meta}가 객체여야 한다.</li>
 *   <li>{@code report.bundle.cardIds}가 실행의 묶음 카드와 같아야 한다(차례 무관).</li>
 *   <li>블록의 {@code cardId}, {@code calc} 블록의 {@code inputs[].cardId}, {@code appendix}·{@code basis}·{@code aiCards}의
 *       {@code cardId}가 모두 묶음 안이어야 한다.</li>
 *   <li>참고 의견({@code opinions[]})은 계약 칸만 남긴다. 목표가 금액·예상 상승률 같은 칸은 지운다(analyst-view.md V6).</li>
 *   <li>{@code schemaVersion}·{@code report}·{@code meta} 밖의 최상위 칸은 버린다.</li>
 * </ul>
 * 어긋나면 예외를 던져 저장하지 않는다(다시 시도하다 한도에서 작업이 {@code FAILED}). 숫자는 다시 계산하지 않는다(agent가 한다).
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. 실패하면 예외를 던져 완료 확정까지 함께 되돌린다.
 */
@Component
@RequiredArgsConstructor
public class ReportResultHandler implements JobResultHandler {

    /** 저장하는 최상위 칸(ai-contract 2.21). */
    static final List<String> FIELDS = List.of("schemaVersion", "report", "meta");

    /** 참고 의견 한 건에 남기는 칸(ai-contract 2.21 예시). 이 밖의 칸(목표가 금액·예상 상승률 등)은 지운다. */
    static final List<String> OPINION_FIELDS = List.of("company", "status", "opinion", "targetDirection", "agenda",
            "model", "message", "currentPrice", "evidenceTypes", "missingInputs");

    /** {@code cardId}가 묶음 안이어야 하는 목록 칸. */
    private static final List<String> CARD_LISTS = List.of("appendix", "basis", "aiCards");

    private final ReportRunRepository runRepository;

    /** 보고서 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.REPORT;
    }

    /**
     * 작업에 연결된 묶음 실행을 찾아 결과를 다시 확인해 저장한다.
     *
     * @throws IllegalStateException 실행이 없거나, 결과 모양이 계약과 다르거나, 묶음 밖 카드를 가리킬 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        ReportRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 보고서 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = SummaryJson.tree(result == null ? Map.of() : result);
        if (!(tree instanceof ObjectNode root)) {
            throw new IllegalStateException("보고서 결과가 객체가 아닙니다: jobId=" + jobId);
        }
        JsonNode version = root.path("schemaVersion");
        if (!version.isIntegralNumber() || version.asInt() != 1) {
            throw new IllegalStateException("모르는 보고서 결과판입니다: jobId=" + jobId + ", schemaVersion=" + version);
        }
        if (!(root.get("report") instanceof ObjectNode report) || !(root.get("meta") instanceof ObjectNode)) {
            throw new IllegalStateException("보고서 결과에 report나 meta가 없습니다: jobId=" + jobId);
        }

        Set<String> bundle = new HashSet<>(ReportService.cardIdsOf(run));
        Set<String> reported = new HashSet<>();
        report.path("bundle").path("cardIds").forEach(n -> reported.add(n.asString("")));
        if (!reported.equals(bundle)) {
            throw new IllegalStateException("보고서 결과의 묶음 카드가 실행과 다릅니다: jobId=" + jobId);
        }
        for (JsonNode section : report.path("sections")) {
            for (JsonNode block : section.path("blocks")) {
                requireInBundle(block, bundle, jobId);
                for (JsonNode input : block.path("inputs")) {
                    requireInBundle(input, bundle, jobId);
                }
            }
        }
        for (String list : CARD_LISTS) {
            for (JsonNode item : report.path(list)) {
                requireInBundle(item, bundle, jobId);
            }
        }
        for (JsonNode opinion : report.path("opinions")) {
            if (opinion instanceof ObjectNode o) {
                o.retain(OPINION_FIELDS);
            }
        }
        root.retain(FIELDS);
        run.complete(SummaryJson.write(root));
        runRepository.save(run);
    }

    /** 칸에 {@code cardId}가 있으면 묶음 안이어야 한다. */
    private static void requireInBundle(JsonNode node, Set<String> bundle, Long jobId) {
        JsonNode cardId = node.path("cardId");
        if (!cardId.isMissingNode() && !cardId.isNull() && !bundle.contains(cardId.asString(""))) {
            throw new IllegalStateException("보고서 결과가 묶음 밖 카드를 가리킵니다: jobId=" + jobId + ", cardId=" + cardId);
        }
    }
}
