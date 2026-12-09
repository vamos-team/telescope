package com.telescope.research.analystview.service;

import com.telescope.research.analysis.service.EvidenceScope;
import com.telescope.research.analystview.entity.AnalystViewRun;
import com.telescope.research.analystview.repository.AnalystViewRunRepository;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import com.telescope.research.summary.service.SummaryJson;
import com.telescope.research.summary.service.SummaryResultHandler;
import com.telescope.research.summary.service.SummaryScope;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 애널리스트 Agent 작업이 끝나면 결과를 다시 확인해 그 실행의 결과로 저장한다(#657, api-spec.md 7.10, analyst-view.md V6·V7).
 *
 * <ul>
 *   <li>핵심 칸: {@code schemaVersion}이 1, {@code company}가 실행과 같고, 투자의견·목표가 방향의 라벨이 정해진 값이며 확률이
 *       0~1이어야 한다. 어긋나면 결과를 완료하지 않는다(다시 시도하다 한도에서 작업이 {@code FAILED}).</li>
 *   <li>요약 cite(C6·C9·C10): 범위는 정리와 같이 고른 카드와 그중 비교·차트 카드의 원본 표({@link SummaryScope})다. 문서 cite는
 *       고른 문서 카드의 허용 버전이어야 하고 {@code cardId}가 그 카드여야 한다. 뉴스 cite {@code [news:기사]}는 같은 기사의
 *       고른 뉴스 카드가 있어야 한다. 발행일은 있고 기준 시점 이하, 공시 표 셀은 접수일도 직접 본다. 어긋난 cite만 빼고 센다.</li>
 *   <li>본문에 남은 cite 밖의 cite가 있으면 결과를 완료하지 않는다(agent가 이미 지우므로 계약 어긋남).</li>
 *   <li>현재 주가 기준일이 기준 시점 뒤면 {@code currentPrice}를 비우고 경고를 남긴다. 근거 카드는 범위 안 것만 남긴다.
 *       아젠다 8개·근거 유형 3개를 넘는 것은 뺀다.</li>
 *   <li>계약 밖 칸(목표가 금액·예상 상승률 등)은 저장하지 않는다(V6).</li>
 * </ul>
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. 실패하면 예외를 던져 완료 확정까지 함께 되돌린다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class AnalystViewResultHandler implements JobResultHandler {

    /** 저장하는 결과 칸(ai-contract 2.19). 이 밖의 칸은 버린다. */
    static final List<String> FIELDS = List.of("schemaVersion", "company", "opinion", "targetDirection",
            "currentPrice", "agenda", "evidenceTypes", "summary", "evidenceCardIds", "meta");
    static final Set<String> OPINION_LABELS = Set.of("BUY", "HOLD", "SELL");
    static final Set<String> DIRECTION_LABELS = Set.of("UP", "KEEP", "DOWN");
    static final int AGENDA_MAX = 8;
    static final int EVIDENCE_TYPES_MAX = 3;
    static final String PRICE_AFTER_AS_OF_WARNING = "현재 주가 기준일이 기준 시점 뒤라 현재 주가를 뺐습니다.";

    /** 본문 안의 근거 ID: 문서·대시보드·뉴스와 표 셀({@code SummaryResultHandler}의 규칙에 뉴스를 더함). */
    private static final Pattern BODY_CITE =
            Pattern.compile("\\[(?:doc:[^\\[\\]]+|dash:[^\\[\\]]+|news:[^\\[\\]]+|[^\\[\\]\\s]+#r\\d+c\\d+)]");

    /** 문서 cite {@code [doc:버전]}·{@code [doc:버전#f번호]}에서 버전 번호. */
    private static final Pattern DOC_CITE = Pattern.compile("^\\[?doc:([^#\\]]+)(?:#[^\\]]*)?]?$");

    /** 뉴스 cite {@code [news:기사]}에서 기사 ID. */
    private static final Pattern NEWS_CITE = Pattern.compile("^\\[?news:([^\\]]+)]?$");

    private final AnalystViewRunRepository runRepository;

    /** 애널리스트 Agent 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.ANALYST_VIEW;
    }

    /**
     * 작업에 연결된 실행을 찾아 결과를 다시 확인해 저장한다.
     *
     * @throws IllegalStateException 실행이 없거나, 핵심 칸이 계약과 다르거나, 본문에 범위 밖 cite가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        AnalystViewRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 애널리스트 Agent 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = SummaryJson.tree(result == null ? Map.of() : result);
        if (!(tree instanceof ObjectNode root)) {
            throw new IllegalStateException("애널리스트 Agent 결과가 객체가 아닙니다: jobId=" + jobId);
        }
        requireCore(root, run, jobId);
        if (!(root.get("summary") instanceof ObjectNode summary)) {
            throw new IllegalStateException("애널리스트 Agent 결과에 summary가 없습니다: jobId=" + jobId);
        }
        root.retain(FIELDS);
        ObjectNode meta = root.get("meta") instanceof ObjectNode m ? m : root.putObject("meta");

        JsonNode snapshotCards = SummaryJson.read(run.getCanvasSnapshot()).path("cards");
        Set<String> cardIds = SummaryScope.cardIds(snapshotCards, AnalystViewService.selectedOf(run));
        Map<String, Set<String>> docCards = SummaryScope.docCards(snapshotCards, cardIds);
        Map<String, Set<String>> versionCards = new HashMap<>();
        SummaryJson.read(run.getAllowedDocuments()).forEach(d -> {
            Set<String> cards = docCards.get(d.path("documentId").asString(""));
            if (cards != null && d.path("documentVersionId").isString()) {
                versionCards.put(d.path("documentVersionId").asString(), cards);
            }
        });
        Map<String, Set<String>> newsCards = new HashMap<>();
        docCards.forEach((docId, cards) -> {
            if (docId.startsWith("news:")) {
                newsCards.put(docId.substring("news:".length()), cards);
            }
        });
        EvidenceScope scope = EvidenceScope.of(SummaryScope.cardsIn(snapshotCards, cardIds),
                versionCards.keySet().stream().map(Long::valueOf).toList());

        int dropped = 0;
        Set<String> kept = new HashSet<>();
        if (summary.get("cites") instanceof ArrayNode cites) {
            for (int i = cites.size() - 1; i >= 0; i--) {
                JsonNode c = cites.get(i);
                String cite = text(c.get("cite"));
                if (cite != null && inScope(cite, c.get("cardId"), scope, versionCards, newsCards)
                        && SummaryResultHandler.tableFiledOnOrBefore(cite, run.getAsOfDate())
                        && onOrBefore(c.get("publishedDate"), run.getAsOfDate())) {
                    kept.add(cite);
                } else {
                    cites.remove(i);
                    dropped++;
                }
            }
        } else {
            if (summary.has("cites") && !summary.get("cites").isNull()) {
                log.warn("애널리스트 Agent 결과의 cites가 목록이 아니어서 비웠다: jobId={}", jobId);
                dropped++;
            }
            summary.set("cites", summary.arrayNode());
        }

        String body = text(summary.get("body"));
        Matcher m = BODY_CITE.matcher(body == null ? "" : body);
        while (m.find()) {
            if (!kept.contains(m.group())) {
                throw new IllegalStateException("애널리스트 Agent 본문에 범위·기준 시점 밖 근거가 있습니다: jobId=" + jobId
                        + ", cite=" + m.group());
            }
        }

        checkCurrentPrice(root, meta, run.getAsOfDate());
        keepWithin(root, "evidenceCardIds", cardIds);
        limit(root, "agenda", AGENDA_MAX);
        limit(root, "evidenceTypes", EVIDENCE_TYPES_MAX);

        run.complete(SummaryJson.write(root), dropped);
        if (dropped > 0) {
            log.info("애널리스트 Agent 결과에서 범위·기준 시점 밖 cite를 뺐다: analystViewRunId={}, droppedCites={}",
                    run.getId(), dropped);
        }
    }

    /** 카드의 핵심 칸(버전·회사·투자의견·목표가 방향)이 계약 모양인지. 아니면 저장하지 않는다(V7). */
    private static void requireCore(ObjectNode root, AnalystViewRun run, Long jobId) {
        JsonNode version = root.get("schemaVersion");
        if (version == null || !version.isIntegralNumber() || version.asInt() != 1) {
            throw new IllegalStateException("애널리스트 Agent 결과의 schemaVersion이 1이 아닙니다: jobId=" + jobId);
        }
        if (!run.getCompany().equals(text(root.get("company")))) {
            throw new IllegalStateException("애널리스트 Agent 결과의 회사가 요청과 다릅니다: jobId=" + jobId);
        }
        requireLabeled(root.get("opinion"), OPINION_LABELS, "opinion", jobId);
        requireLabeled(root.get("targetDirection"), DIRECTION_LABELS, "targetDirection", jobId);
    }

    /** {@code {label, probs}}: 라벨은 정해진 값, 확률은 정해진 키에 0~1 숫자. */
    private static void requireLabeled(JsonNode node, Set<String> labels, String field, Long jobId) {
        if (!(node instanceof ObjectNode obj) || !labels.contains(text(obj.get("label")))) {
            throw new IllegalStateException("애널리스트 Agent 결과의 " + field + " 라벨이 계약과 다릅니다: jobId=" + jobId);
        }
        JsonNode probs = obj.get("probs");
        if (probs == null || probs.isNull()) {
            return;
        }
        if (!(probs instanceof ObjectNode p)) {
            throw new IllegalStateException("애널리스트 Agent 결과의 " + field + " 확률이 객체가 아닙니다: jobId=" + jobId);
        }
        for (Map.Entry<String, JsonNode> e : p.properties()) {
            JsonNode v = e.getValue();
            if (!labels.contains(e.getKey()) || !v.isNumber() || v.asDouble() < 0 || v.asDouble() > 1) {
                throw new IllegalStateException("애널리스트 Agent 결과의 " + field + " 확률이 계약과 다릅니다: jobId=" + jobId);
            }
        }
    }

    /** 문서·뉴스 cite는 고른 카드와 이어지는지, 그 밖(표 셀·대시보드)은 범위 안인지. */
    private static boolean inScope(String cite, JsonNode cardId, EvidenceScope scope,
                                   Map<String, Set<String>> versionCards, Map<String, Set<String>> newsCards) {
        String id = cardId != null && cardId.isString() ? cardId.asString() : null;
        Matcher news = NEWS_CITE.matcher(cite.strip());
        if (news.matches()) {
            Set<String> cards = newsCards.get(news.group(1).strip());
            return cards != null && (id == null || cards.contains(id));
        }
        if (!scope.allows(cite)) {
            return false;
        }
        Matcher doc = DOC_CITE.matcher(cite.strip());
        if (!doc.matches()) {
            return true;
        }
        Set<String> cards = versionCards.get(doc.group(1));
        return cards != null && id != null && cards.contains(id);
    }

    /** 현재 주가 기준일이 없거나 기준 시점 뒤면 비우고, 뒤였으면 경고를 남긴다. */
    private static void checkCurrentPrice(ObjectNode root, ObjectNode meta, LocalDate asOfDate) {
        JsonNode price = root.get("currentPrice");
        if (price == null || price.isNull()) {
            root.putNull("currentPrice");
            return;
        }
        boolean ok = price instanceof ObjectNode p && p.path("value").isNumber() && p.path("value").asDouble() > 0
                && onOrBefore(p.get("date"), asOfDate);
        if (!ok) {
            root.putNull("currentPrice");
            ArrayNode warnings = meta.get("warnings") instanceof ArrayNode w ? w : meta.putArray("warnings");
            warnings.add(PRICE_AFTER_AS_OF_WARNING);
        }
    }

    /** 목록 칸에서 범위 밖 ID를 뺀다. 목록이 아니면 빈 목록으로 둔다. */
    private static void keepWithin(ObjectNode root, String field, Set<String> allowed) {
        if (!(root.get(field) instanceof ArrayNode items)) {
            root.putArray(field);
            return;
        }
        for (int i = items.size() - 1; i >= 0; i--) {
            if (!items.get(i).isString() || !allowed.contains(items.get(i).asString())) {
                items.remove(i);
            }
        }
    }

    /** 목록 칸을 앞에서부터 {@code max}개로 줄인다. 목록이 아니면 빈 목록으로 둔다. */
    private static void limit(ObjectNode root, String field, int max) {
        if (!(root.get(field) instanceof ArrayNode items)) {
            root.putArray(field);
            return;
        }
        while (items.size() > max) {
            items.remove(items.size() - 1);
        }
    }

    /** 날짜가 있고 기준 시점 이하인지. 형식이 틀리면 없는 것으로 본다. */
    private static boolean onOrBefore(JsonNode date, LocalDate asOfDate) {
        String value = text(date);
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
