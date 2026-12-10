package com.telescope.research.cardplan.service;

import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsLiveException;
import com.telescope.research.infra.python.NewsPinned;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 카드 구성 결과 중 <b>네이버에서 찾은 뉴스 카드</b>({@code source: "live"})를 고르기로 저장하고, 서버가 고정한 기사 ID·발행일로
 * 바꾼다(#759, {@code news-live-agent.md} D2·D3).
 *
 * <p>쓰기(고르기)는 backend 경로에만 둔다. 사용자 고르기와 같은 ingestion-worker 경로({@link NewsLiveClient#pin})라 언론사·주소·
 * {@code item} 칸 타입 검사가 같다. 기준 시점은 Agent가 보낸 날짜가 아니라 고르기 응답의 발행일(고를 때 고정한 시각, #761)로
 * {@link CardPlanCheck}가 다시 본다. 저장하지 못한 카드는 그 카드만 빠지게 표시한다.
 *
 * <p>{@link CardPlanResultHandler#prepareResult}에서 트랜잭션 밖으로 부른다. 같은 결과로 두 번 불려도 고르기는 같은 원본을
 * 덮어쓰고 처음 시각을 유지하므로 결과가 같다.
 */
@Slf4j
@Component
public class CardPlanLiveNews {

    /** 한 결과에서 고르는 네이버 기사 수 상한(#735 L3, 뉴스 카드 상한과 같다). 넘는 카드는 뺀다. */
    static final int MAX_LIVE = 3;
    static final String SOURCE_LIVE = "live";
    static final String SAVE_FAILED_WARNING = "네이버에서 찾은 기사 %d건을 저장하지 못해 뺐습니다.";

    private final NewsLiveClient newsLive;
    /** 회사 짧은 이름(SKT·KT·LGU+·SKB) → DART 고유번호. */
    private final Map<String, String> corpCodes;

    public CardPlanLiveNews(NewsLiveClient newsLive, DataSyncProperties dataSync) {
        this.newsLive = newsLive;
        Map<String, String> codes = new HashMap<>();
        dataSync.companyNames().forEach((code, name) -> codes.put(name, code));
        this.corpCodes = Map.copyOf(codes);
    }

    /**
     * 결과의 네이버 뉴스 카드를 고르기로 저장한다. 성공하면 {@code articleId}·{@code publishedDate}를 서버 값으로 바꾸고
     * {@code source}·{@code item}·{@code company}를 지운다. 실패·상한 초과·발행일 모름이면 {@code articleId}를 비워
     * {@link CardPlanCheck}가 그 카드를 빼게 하고, 저장 실패가 있었으면 {@code meta.warnings}에 한 줄 남긴다.
     *
     * @param result      ai 결과(바꾼다)
     * @param cardPlanRunId 로그용 실행 번호
     * @param requestedBy 로그용 요청 사용자
     * @return 같은 {@code result}
     */
    JsonNode pinLiveNews(JsonNode result, Long cardPlanRunId, Long requestedBy) {
        if (!(result instanceof ObjectNode root) || !(root.get("cards") instanceof ArrayNode cards)) {
            return result;
        }
        int live = 0;
        int failed = 0;
        Map<String, NewsPinned> pinnedByItem = new LinkedHashMap<>();
        for (JsonNode node : cards) {
            if (!(node instanceof ObjectNode card) || !"news".equals(text(card.get("kind")))
                    || !SOURCE_LIVE.equals(text(card.get("source")))) {
                continue;
            }
            NewsPinned pinned = ++live > MAX_LIVE ? null : pin(card, pinnedByItem);
            if (pinned == null || pinned.publishedDate() == null) {
                if (live <= MAX_LIVE) {
                    failed++;
                }
                card.putNull("articleId");
            } else {
                card.put("articleId", pinned.articleId());
                card.put("publishedDate", pinned.publishedDate().toString());
                log.info("카드 구성에서 네이버 기사를 골랐다: cardPlanRunId={}, userId={}, articleId={}",
                        cardPlanRunId, requestedBy, pinned.articleId());
            }
            card.remove("source");
            card.remove("item");
            card.remove("company");
        }
        if (failed > 0) {
            ObjectNode meta = root.get("meta") instanceof ObjectNode m ? m : root.putObject("meta");
            ArrayNode warnings = meta.get("warnings") instanceof ArrayNode w ? w : meta.putArray("warnings");
            warnings.add(SAVE_FAILED_WARNING.formatted(failed));
        }
        return result;
    }

    /** 카드 하나를 고르기로 저장한다. 회사·{@code item}이 없거나 저장하지 못하면 {@code null}. 같은 원본은 한 번만 보낸다. */
    private NewsPinned pin(ObjectNode card, Map<String, NewsPinned> pinnedByItem) {
        String corp = corpCodes.get(text(card.get("company")));
        if (corp == null || !(card.get("item") instanceof ObjectNode item) || item.isEmpty()) {
            return null;
        }
        String key = corp + "|" + item;
        if (pinnedByItem.containsKey(key)) {
            return pinnedByItem.get(key);
        }
        NewsPinned pinned;
        try {
            pinned = newsLive.pin(corp, "", CardPlanJson.plainMap(item));
        } catch (NewsLiveException e) {
            log.warn("카드 구성의 네이버 기사를 저장하지 못했다: kind={}", e.kind());
            pinned = null;
        }
        pinnedByItem.put(key, pinned);
        return pinned;
    }

    private static String text(JsonNode node) {
        return node != null && node.isString() ? node.asString() : null;
    }
}
