package com.telescope.research.claim.service;

import com.telescope.research.analysis.service.EvidenceScope;
import com.telescope.research.claim.entity.ClaimRun;
import com.telescope.research.claim.repository.ClaimRunRepository;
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
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 주장 만들기 작업이 끝나면 근거를 다시 확인해 그 실행의 결과로 저장한다(#498, docs/ai/agent-claim.md 7.3, PR #505 리뷰 ②·③).
 *
 * <ul>
 *   <li>범위(C6·C10): research가 실행할 때 고정한 고른 카드와 그중 비교 카드의 원본 표({@link ClaimScope}), 허용 문서로 판단한다.
 *       워커가 돌려준 {@code meta.usedCardIds}·{@code expandedSourceCardIds}가 이 범위를 벗어나면 결과를 완료하지 않는다.</li>
 *   <li>기준 시점(C9): 근거의 발행일은 {@code claim.cites[].publishedDate}로 본다. 있고 기준 시점 이하여야 한다.</li>
 *   <li>{@code claim.cites[]}에서 위 둘을 통과한 근거만 남기고, {@code support}·{@code against} 항목의 {@code cites}도 그 근거로
 *       거른다. 근거를 모두 잃은 항목은 뺀다. 뺀 근거 수를 남긴다.</li>
 *   <li>{@code body}(단락)에 남은 근거 밖 cite가 있으면 결과를 완료하지 않는다(워커가 이미 지우므로 계약 어긋남이다).
 *       문장 단위로 다시 지우지는 않는다.</li>
 * </ul>
 * 주장 문장({@code statement})·빈 곳({@code gaps})은 cite가 없는 칸이라 고치지 않는다.
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. 실패하면 예외를 던져 완료 확정까지 함께 되돌린다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class ClaimResultHandler implements JobResultHandler {

    /** 단락 안의 근거 ID: 문서 {@code [doc:…]}, 대시보드 {@code [dash:…]}, 표 셀 {@code […#r{행}c{열}]}. */
    private static final Pattern BODY_CITE = Pattern.compile("\\[(?:doc:[^\\[\\]]+|dash:[^\\[\\]]+|[^\\[\\]\\s]+#r\\d+c\\d+)]");

    private final ClaimRunRepository runRepository;

    /** 주장 만들기 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.CLAIM;
    }

    /**
     * 작업에 연결된 실행을 찾아 근거를 다시 확인한 결과를 저장한다.
     *
     * @throws IllegalStateException 실행이 없거나, 결과에 {@code claim}이 없거나, 워커가 쓴 카드가 범위 밖이거나,
     *                               단락에 범위 밖 cite가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        ClaimRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 주장 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = ClaimJson.tree(result == null ? Map.of() : result);
        if (!(tree instanceof ObjectNode root) || !(root.get("claim") instanceof ObjectNode claim)) {
            throw new IllegalStateException("주장 결과에 claim이 없습니다: jobId=" + jobId);
        }
        JsonNode snapshotCards = ClaimJson.read(run.getCanvasSnapshot()).path("cards");
        List<String> selected = new ArrayList<>();
        ClaimJson.read(run.getSelectedCardIds()).forEach(n -> selected.add(n.asString()));
        Set<String> cardIds = ClaimScope.cardIds(snapshotCards, selected);
        requireWithin(root.path("meta").path("usedCardIds"), new HashSet<>(selected), "usedCardIds", jobId);
        requireWithin(root.path("meta").path("expandedSourceCardIds"), cardIds, "expandedSourceCardIds", jobId);

        List<Long> documents = new ArrayList<>();
        ClaimJson.read(run.getAllowedDocumentVersionIds()).forEach(n -> documents.add(n.asLong()));
        EvidenceScope scope = EvidenceScope.of(ClaimScope.cardsIn(snapshotCards, cardIds), documents);

        int dropped = 0;
        Set<String> kept = new HashSet<>();
        if (claim.get("cites") instanceof ArrayNode cites) {
            for (int i = cites.size() - 1; i >= 0; i--) {
                JsonNode c = cites.get(i);
                String cite = text(c.get("cite"));
                if (cite != null && scope.allows(cite) && publishedOnOrBefore(c.get("publishedDate"), run.getAsOfDate())) {
                    kept.add(cite);
                } else {
                    cites.remove(i);
                    dropped++;
                }
            }
        } else if (claim.has("cites") && !claim.get("cites").isNull()) {
            log.warn("주장 결과의 cites가 목록이 아니어서 비웠다: jobId={}", jobId);
            claim.set("cites", claim.arrayNode());
            dropped++;
        }
        dropped += filterItems(claim, "support", kept, jobId);
        dropped += filterItems(claim, "against", kept, jobId);

        Matcher m = BODY_CITE.matcher(text(claim.get("body")) == null ? "" : text(claim.get("body")));
        while (m.find()) {
            if (!kept.contains(m.group())) {
                throw new IllegalStateException("주장 단락에 범위·기준 시점 밖 근거가 있습니다: jobId=" + jobId + ", cite=" + m.group());
            }
        }
        run.complete(ClaimJson.write(tree), dropped);
        if (dropped > 0) {
            log.info("주장 결과에서 범위·기준 시점 밖 근거를 뺐다: claimRunId={}, dropped={}", run.getId(), dropped);
        }
    }

    /**
     * {@code support}·{@code against} 항목의 {@code cites}를 남긴 근거로 거르고, 근거를 모두 잃은 항목은 뺀다. 뺀 cite 수를 돌려준다.
     * 목록이 아닌 값이면 확인할 수 없어 빈 목록으로 바꾸고 1을 돌려준다.
     */
    private static int filterItems(ObjectNode claim, String field, Set<String> kept, Long jobId) {
        JsonNode node = claim.get(field);
        if (node == null || node.isNull()) {
            return 0;
        }
        if (!(node instanceof ArrayNode items)) {
            log.warn("주장 결과의 {}가 목록이 아니어서 비웠다: jobId={}", field, jobId);
            claim.set(field, claim.arrayNode());
            return 1;
        }
        int removed = 0;
        for (int i = items.size() - 1; i >= 0; i--) {
            if (!(items.get(i) instanceof ObjectNode item) || !(item.get("cites") instanceof ArrayNode cites)) {
                items.remove(i);
                removed++;
                continue;
            }
            for (int j = cites.size() - 1; j >= 0; j--) {
                if (!kept.contains(text(cites.get(j)))) {
                    cites.remove(j);
                    removed++;
                }
            }
            if (cites.isEmpty()) {
                items.remove(i);
            }
        }
        return removed;
    }

    /** 워커가 돌려준 카드 목록이 범위 안에 있는지. 없거나 비어 있으면 통과한다. */
    private static void requireWithin(JsonNode ids, Set<String> allowed, String field, Long jobId) {
        for (JsonNode id : ids) {
            if (!id.isString() || !allowed.contains(id.asString())) {
                throw new IllegalStateException("주장 결과의 " + field + "에 범위 밖 카드가 있습니다: jobId=" + jobId);
            }
        }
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
