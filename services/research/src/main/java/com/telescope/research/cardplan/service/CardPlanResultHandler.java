package com.telescope.research.cardplan.service;

import com.telescope.research.cardplan.entity.CardPlanRun;
import com.telescope.research.cardplan.repository.CardPlanRunRepository;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.HashMap;
import java.util.Map;

/**
 * 카드 구성 결과를 범위를 다시 확인해 저장한다(#527, docs/backend/card-plan.md 3장). 확인 규칙은 {@link CardPlanCheck}.
 * 저장하는 값은 {@code { cards, links, warnings }}이고, 뺀 수는 {@link CardPlanRun#getDroppedCount()}에 남긴다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class CardPlanResultHandler implements JobResultHandler {

    private final CardPlanRunRepository runRepository;
    private final CardPlanLiveNews liveNews;

    /** 카드 구성 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.CARD_PLAN;
    }

    /**
     * 저장 전 준비(#759, 트랜잭션 밖): 네이버에서 찾은 뉴스 카드({@code source: "live"})를 고르기로 저장하고 서버가 고정한
     * 기사 ID·발행일로 바꾼다. 기준 시점은 {@link #saveResult}의 {@link CardPlanCheck}가 이 발행일로 다시 본다.
     * 실행이 없으면 그대로 둔다(저장 단계가 오류로 알린다).
     */
    @Override
    public Object prepareResult(Long jobId, Object result) {
        return runRepository.findByJobId(jobId)
                .<Object>map(run -> liveNews.pinLiveNews(CardPlanJson.tree(result == null ? java.util.Map.of() : result),
                        run.getId(), run.getRequestedBy()))
                .orElse(result);
    }

    /**
     * 작업에 연결된 실행을 찾아 범위를 다시 확인한 배치안을 저장한다.
     *
     * @throws IllegalStateException 실행이 없거나, 결과가 객체가 아니거나 {@code cards}·{@code links}가 목록이 아닐 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        CardPlanRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 카드 구성 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = CardPlanJson.tree(result == null ? Map.of() : result);
        if (!tree.isObject()) {
            throw new IllegalStateException("카드 구성 결과가 객체가 아닙니다: jobId=" + jobId);
        }
        CardPlanCheck.Result checked;
        try {
            checked = CardPlanCheck.check(tree, run.getAsOfDate(), run.getDataVersionId() != null, allowedOf(run));
        } catch (IllegalArgumentException e) {
            throw new IllegalStateException(e.getMessage() + " jobId=" + jobId, e);
        }
        ObjectNode saved = checked.plan();
        saved.putArray("warnings").addAll(checked.warnings().stream().map(saved::textNode).toList());
        // ai가 붙인 실제 사용 LLM(#988, ai-contract 2.22)은 확인 대상이 아니라 그대로 옮긴다. 다른 결과 처리기는 받은 결과를 고쳐 저장해 남는다(#1018)
        JsonNode llm = tree.get("llm");
        if (llm != null && llm.isObject()) {
            saved.set("llm", llm.deepCopy());
        }
        if (checked.dropped() > 0) {
            log.info("카드 구성 재확인에서 뺀 수: jobId={}, dropped={}", jobId, checked.dropped());
        }
        run.complete(CardPlanJson.write(saved), checked.dropped());
        runRepository.save(run);
    }

    /** 실행에 고정한 허용 문서: 문서 번호 → 발행일. 발행일이 없거나 읽지 못하면 넣지 않는다(그 문서 카드는 빠진다). */
    private static Map<String, LocalDate> allowedOf(CardPlanRun run) {
        Map<String, LocalDate> allowed = new HashMap<>();
        CardPlanJson.read(run.getAllowedDocuments()).forEach(d -> {
            String id = d.path("documentId").asString(null);
            String published = d.path("publishedDate").asString(null);
            if (id != null && published != null) {
                try {
                    allowed.put(id, LocalDate.parse(published));
                } catch (DateTimeParseException e) {
                    log.warn("허용 문서 발행일을 읽지 못했다: cardPlanRunId={}, documentId={}", run.getId(), id);
                }
            }
        });
        return allowed;
    }
}
