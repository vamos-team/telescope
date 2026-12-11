package com.telescope.research.summary.service;

import com.telescope.research.company.service.CompanyCatalog;
import com.telescope.research.analysis.service.EvidenceScope;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobResultHandler;
import com.telescope.research.summary.entity.SummaryRun;
import com.telescope.research.summary.repository.SummaryRunRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 정리 작업이 끝나면 cite를 다시 확인해 그 실행의 결과로 저장한다(#630, docs/ai/agent-summary.md 7.3).
 *
 * <ul>
 *   <li>범위(C6·C10): research가 실행할 때 고정한 고른 카드와 그중 비교·차트 카드의 원본 표({@link SummaryScope})로 판단한다.
 *       문서 cite({@code [doc:버전]})는 허용 문서 중 <b>고른 문서 카드</b>({@code docId})의 버전만 인정하고, 그 cite의
 *       {@code cardId}도 그 문서 카드여야 한다(고르지 않은 문서는 허용 목록에 있어도 근거가 아니다).
 *       워커가 돌려준 {@code meta.usedCardIds}·{@code expandedSourceCardIds}가 이 범위를 벗어나면 결과를 완료하지 않는다.</li>
 *   <li>기준 시점(C9): 근거의 발행일은 {@code summary.cites[].publishedDate}로 본다. 있고 기준 시점 이하여야 한다.
 *       공시 표 cite는 워커 값만 믿지 않고 {@code tableId} 앞 8자리 접수일도 기준 시점 이하인지 직접 본다(카드 구성
 *       {@code CardPlanCheck}와 같은 방식). 캔버스 분기를 앞으로 되돌리면(#616) 기준 시점 뒤 접수 표 카드가 캔버스에 있을 수 있다.</li>
 *   <li>뉴스 cite({@code [news:기사]}, #703)는 같은 기사의 고른 뉴스 카드({@code docId} = {@code news:기사})가 있고 {@code cardId}가
 *       그 카드일 때만 인정한다. 발행일 확인(C9)은 다른 근거와 같다.</li>
 *   <li>{@code summary.cites[]}에서 위 둘을 통과한 근거만 남기고, {@code claims[].cites}도 그 근거로 거른다. cite를 모두 잃은 주장은
 *       뺀다. 뺀 cite 수를 남긴다.</li>
 *   <li>{@code body}에 남은 근거 밖 cite가 있으면 결과를 완료하지 않는다(워커가 이미 문장째 지우므로 계약 어긋남이다).</li>
 *   <li>결과 v3(AI 인사이트, #718)는 {@code summary.insights[]} 항목마다 {@code cites}와 {@code text} 안의 cite가 모두 위에서 남은
 *       근거여야 한다. 하나라도 어긋나거나 모양이 틀린 항목은 <b>그 항목만</b> 빼고(인사이트는 부가 칸이라 결과를 실패시키지 않는다)
 *       뺀 수를 {@code meta.droppedInsightCount}에 남긴다.</li>
 * </ul>
 * 빈 곳({@code gaps})·제목({@code title})은 cite가 없는 칸이라 고치지 않는다.
 *
 * <p>차트({@code summary.charts}, agent-summary.md 7.3)는 {@link SummaryCharts}가 다시 확인한다. 차트 점의 cite는 고른 카드의
 * 행·열과 다를 수 있어 cite 범위로는 보지 않고, 프리셋·단위·회사·기간·발행일과 이어진 주장으로 본다. 어긋난 차트만 빼고 수를 남긴다.
 *
 * <p>{@code JobService}가 작업 행을 잠근 트랜잭션 안에서 부른다. 실패하면 예외를 던져 완료 확정까지 함께 되돌린다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class SummaryResultHandler implements JobResultHandler {

    /** 본문 안의 근거 ID: 문서 {@code [doc:…]}, 대시보드 {@code [dash:…]}, 뉴스 {@code [news:…]}(#703), 표 셀 {@code […#r{행}c{열}]}. */
    private static final Pattern BODY_CITE =
            Pattern.compile("\\[(?:doc:[^\\[\\]]+|dash:[^\\[\\]]+|news:[^\\[\\]]+|[^\\[\\]\\s]+#r\\d+c\\d+)]");

    /** 뉴스 cite {@code [news:기사]}에서 기사 ID(#703). 고른 뉴스 카드의 {@code docId}는 {@code news:기사}다. */
    private static final Pattern NEWS_CITE = Pattern.compile("^\\[?news:([^\\]]+)]?$");

    /** 문서 cite {@code [doc:버전]}·{@code [doc:버전#f번호]}에서 버전 번호. */
    private static final Pattern DOC_CITE = Pattern.compile("^\\[?doc:([^#\\]]+)(?:#[^\\]]*)?]?$");

    /** 공시 표 셀 cite: 접수번호(앞 8자리가 접수일) + 표 코드 + 행·열. */
    private static final Pattern FILING_CELL_CITE = Pattern.compile("^\\[?(\\d{8})\\d{6}:[A-Za-z0-9_]+#r\\d+c\\d+]?$");

    /** AI 인사이트 칸({@code summary.insights})이 생긴 결과 버전(#660, #718). */
    static final int INSIGHTS_SCHEMA_VERSION = 3;

    /** research가 결과 {@code meta}에 남기는 뺀 인사이트 항목 수의 칸 이름(#718). */
    static final String DROPPED_INSIGHT_COUNT = "droppedInsightCount";

    /** 뉴스 카드의 {@code docId} 앞머리. */
    private static final String NEWS_PREFIX = "news:";

    private final SummaryRunRepository runRepository;
    /** 요약 차트에 쓸 수 있는 회사(켜진 상장사, 회사 표 #899). */
    private final CompanyCatalog companies;

    /** 정리 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.SUMMARY;
    }

    /**
     * 작업에 연결된 실행을 찾아 cite를 다시 확인한 결과를 저장한다.
     *
     * @throws IllegalStateException 실행이 없거나, 결과에 {@code summary}가 없거나, 워커가 쓴 카드가 범위 밖이거나,
     *                               본문에 범위 밖 cite가 있을 때
     */
    @Override
    public void saveResult(Long jobId, Object result) {
        SummaryRun run = runRepository.findByJobId(jobId)
                .orElseThrow(() -> new IllegalStateException("작업에 연결된 정리 실행이 없습니다: jobId=" + jobId));
        JsonNode tree = SummaryJson.tree(result == null ? Map.of() : result);
        if (!(tree instanceof ObjectNode root) || !(root.get("summary") instanceof ObjectNode summary)) {
            throw new IllegalStateException("정리 결과에 summary가 없습니다: jobId=" + jobId);
        }
        JsonNode snapshotCards = SummaryJson.read(run.getCanvasSnapshot()).path("cards");
        List<String> selected = selectedOf(run);
        Set<String> cardIds = SummaryScope.cardIds(snapshotCards, selected);
        requireWithin(root.path("meta").path("usedCardIds"), new HashSet<>(selected), "usedCardIds", jobId);
        requireWithin(root.path("meta").path("expandedSourceCardIds"), cardIds, "expandedSourceCardIds", jobId);

        // 허용 문서 중 고른 문서 카드의 문서만: 문서 버전 → 그 문서를 담은 고른 카드
        Map<String, Set<String>> docCards = SummaryScope.docCards(snapshotCards, cardIds);
        Map<String, Set<String>> versionCards = new HashMap<>();
        SummaryJson.read(run.getAllowedDocuments()).forEach(d -> {
            Set<String> cards = docCards.get(d.path("documentId").asString(""));
            if (cards != null && d.path("documentVersionId").isString()) {
                versionCards.put(d.path("documentVersionId").asString(), cards);
            }
        });
        // 고른 뉴스 카드(#703): 기사 ID → 그 기사를 담은 고른 카드
        Map<String, Set<String>> newsCards = new HashMap<>();
        docCards.forEach((docId, cards) -> {
            if (docId.startsWith(NEWS_PREFIX)) {
                newsCards.put(docId.substring(NEWS_PREFIX.length()), cards);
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
                        && tableFiledOnOrBefore(cite, run.getAsOfDate())
                        && publishedOnOrBefore(c.get("publishedDate"), run.getAsOfDate())) {
                    kept.add(cite);
                } else {
                    cites.remove(i);
                    dropped++;
                }
            }
        } else if (summary.has("cites") && !summary.get("cites").isNull()) {
            log.warn("정리 결과의 cites가 목록이 아니어서 비웠다: jobId={}", jobId);
            summary.set("cites", summary.arrayNode());
            dropped++;
        }
        // 주장을 거르기 전 순번 → 남은 순번. 차트의 claimIndexes를 다시 매기는 데 쓴다.
        // 결과 v2(#660, #663)는 주장이 없어 차트를 주장과 잇지 않는다(null을 넘긴다)
        List<Integer> survivors = new ArrayList<>();
        dropped += filterClaims(summary, kept, survivors, jobId);
        boolean v2 = root.path("schemaVersion").asInt(1) >= 2;
        int droppedCharts = SummaryCharts.check(summary, v2 ? null : survivors, run.getAsOfDate(),
                Set.copyOf(companies.listedShortNames()));

        int droppedInsights = 0;
        if (root.path("schemaVersion").asInt(1) >= INSIGHTS_SCHEMA_VERSION) {
            droppedInsights = filterInsights(summary, kept, jobId);
            ObjectNode meta = root.get("meta") instanceof ObjectNode existing ? existing : root.putObject("meta");
            meta.put(DROPPED_INSIGHT_COUNT, droppedInsights);
        }

        String body = text(summary.get("body"));
        Matcher m = BODY_CITE.matcher(body == null ? "" : body);
        while (m.find()) {
            if (!kept.contains(m.group())) {
                throw new IllegalStateException("정리 본문에 범위·기준 시점 밖 근거가 있습니다: jobId=" + jobId + ", cite=" + m.group());
            }
        }
        run.complete(SummaryJson.write(tree), dropped, droppedCharts);
        if (dropped > 0 || droppedCharts > 0 || droppedInsights > 0) {
            log.info("정리 결과에서 범위·기준 시점 밖 cite·차트·인사이트를 뺐다: summaryRunId={}, droppedCites={}, droppedCharts={}, "
                    + "droppedInsights={}", run.getId(), dropped, droppedCharts, droppedInsights);
        }
    }

    /** 실행에 고정한 고른 카드 목록. */
    static List<String> selectedOf(SummaryRun run) {
        List<String> ids = new ArrayList<>();
        SummaryJson.read(run.getSelectedCardIds()).forEach(n -> ids.add(n.asString()));
        return ids;
    }

    /**
     * 주장의 {@code cites}를 남긴 근거로 거르고, cite를 모두 잃은 주장은 뺀다. 뺀 cite 수를 돌려준다.
     * 목록이 아닌 값이면 확인할 수 없어 빈 목록으로 바꾸고 1을 돌려준다.
     *
     * @param survivors 남은 주장의 원래 순번을 남은 순서대로 채운다
     */
    private static int filterClaims(ObjectNode summary, Set<String> kept, List<Integer> survivors, Long jobId) {
        JsonNode node = summary.get("claims");
        if (node == null || node.isNull()) {
            return 0;
        }
        if (!(node instanceof ArrayNode items)) {
            log.warn("정리 결과의 claims가 목록이 아니어서 비웠다: jobId={}", jobId);
            summary.set("claims", summary.arrayNode());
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
            } else {
                survivors.add(0, i);
            }
        }
        return removed;
    }

    /**
     * 결과 v3의 인사이트 항목을 남은 근거로 거른다(#718). 항목은 {@code { key, text, cites[] }}이고, {@code cites}와 {@code text} 안의
     * cite를 합쳐 하나 이상 있어야 하며 모두 {@code kept}에 있어야 남는다. 모양이 틀리거나 근거 밖 cite가 든 항목은 통째로 뺀다
     * (문장 일부만 남기면 해석이 근거와 어긋날 수 있다). 칸이 없으면 빈 목록으로 두고, 목록이 아니면 비우고 1을 돌려준다.
     *
     * @return 뺀 항목 수
     */
    private static int filterInsights(ObjectNode summary, Set<String> kept, Long jobId) {
        JsonNode node = summary.get("insights");
        if (node == null || node.isNull()) {
            summary.set("insights", summary.arrayNode());
            return 0;
        }
        if (!(node instanceof ArrayNode items)) {
            log.warn("정리 결과의 insights가 목록이 아니어서 비웠다: jobId={}", jobId);
            summary.set("insights", summary.arrayNode());
            return 1;
        }
        int removed = 0;
        for (int i = items.size() - 1; i >= 0; i--) {
            if (!insightGrounded(items.get(i), kept)) {
                items.remove(i);
                removed++;
            }
        }
        return removed;
    }

    /** 인사이트 항목 하나가 모양이 맞고, 그 cite(목록 + 글 안)가 하나 이상이며 모두 남은 근거인지. */
    private static boolean insightGrounded(JsonNode item, Set<String> kept) {
        if (!(item instanceof ObjectNode insight) || !(insight.get("cites") instanceof ArrayNode cites)) {
            return false;
        }
        String text = text(insight.get("text"));
        if (text == null || text.isBlank()) {
            return false;
        }
        Set<String> used = new HashSet<>();
        for (JsonNode c : cites) {
            String cite = text(c);
            if (cite == null) {
                return false;
            }
            used.add(cite);
        }
        Matcher m = BODY_CITE.matcher(text);
        while (m.find()) {
            used.add(m.group());
        }
        return !used.isEmpty() && kept.containsAll(used);
    }

    /**
     * 공시 표 cite({@code [접수번호14자리:표코드#r행c열]})면 접수번호 앞 8자리 접수일이 기준 시점 이하인지. 공시 표 모양이
     * 아닌 cite(문서·대시보드)는 참이다.
     */
    public static boolean tableFiledOnOrBefore(String cite, LocalDate asOfDate) {
        Matcher m = FILING_CELL_CITE.matcher(cite.strip());
        if (!m.matches()) {
            return true;
        }
        try {
            return !LocalDate.parse(m.group(1), DateTimeFormatter.BASIC_ISO_DATE).isAfter(asOfDate);
        } catch (DateTimeParseException e) {
            return false;
        }
    }

    /**
     * 근거가 범위 안인지. 뉴스 cite(#703)는 같은 기사의 고른 뉴스 카드가 있고 {@code cardId}가 그 카드여야 한다(애널리스트 Agent와
     * 같은 규칙, 판의 기사라 허용 문서 목록에는 없다). 그 밖은 범위({@link EvidenceScope})와 문서 카드 일치로 본다.
     */
    private static boolean inScope(String cite, JsonNode cardId, EvidenceScope scope, Map<String, Set<String>> versionCards,
                                   Map<String, Set<String>> newsCards) {
        Matcher news = NEWS_CITE.matcher(cite.strip());
        if (news.matches()) {
            Set<String> cards = newsCards.get(news.group(1).strip());
            return cards != null && cardId != null && cardId.isString() && cards.contains(cardId.asString());
        }
        return scope.allows(cite) && docCardMatches(cite, cardId, versionCards);
    }

    /** 문서 cite면 그 {@code cardId}가 그 문서를 담은 고른 문서 카드인지. 문서가 아닌 cite는 늘 참이다. */
    private static boolean docCardMatches(String cite, JsonNode cardId, Map<String, Set<String>> versionCards) {
        Matcher m = DOC_CITE.matcher(cite.strip());
        if (!m.matches()) {
            return true;
        }
        Set<String> cards = versionCards.get(m.group(1));
        return cards != null && cardId != null && cardId.isString() && cards.contains(cardId.asString());
    }

    /** 워커가 돌려준 카드 목록이 범위 안에 있는지. 없거나 비어 있으면 통과한다. */
    private static void requireWithin(JsonNode ids, Set<String> allowed, String field, Long jobId) {
        for (JsonNode id : ids) {
            if (!id.isString() || !allowed.contains(id.asString())) {
                throw new IllegalStateException("정리 결과의 " + field + "에 범위 밖 카드가 있습니다: jobId=" + jobId);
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
