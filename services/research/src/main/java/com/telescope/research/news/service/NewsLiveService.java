package com.telescope.research.news.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.datasync.service.DataSyncProperties;
import com.telescope.research.infra.python.NewsLiveCard;
import com.telescope.research.infra.python.NewsLiveClient;
import com.telescope.research.infra.python.NewsLiveException;
import com.telescope.research.infra.python.NewsThumbnail;
import com.telescope.research.news.dto.NewsLiveSearchResponse;
import com.telescope.research.news.dto.NewsPinRequest;
import com.telescope.research.news.dto.NewsPinResponse;
import com.telescope.research.news.dto.NewsThumbnailsResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 네이버 뉴스 실시간 검색과 기사 고르기(#686, docs/backend/document.md 12장, api-spec.md 7.3).
 *
 * <p>네이버 호출은 ingestion-worker가 한다({@link NewsLiveClient}). research는 회사 확인 · 사용자별 요청 빈도 제한 · 같은 검색의
 * 짧은 캐시를 맡는다. 빈도 제한과 캐시는 이 서버 메모리에만 있다(파드마다 따로, 최선 노력). 고른 기사는 다음 적재 배치에서 판에
 * 들어가므로 바로 열리지 않는다.
 */
@Slf4j
@Service
public class NewsLiveService {

    /** 뉴스 수집 대상 회사(`news_sources.json`과 같음). */
    static final Set<String> COMPANIES = Set.of("SKT", "KT", "LGU+", "SKB");
    static final int QUERY_MAX = 100;
    /** 네이버 정렬(#733): 최신순(기본) · 관련도순. 네이버는 기간 인자가 없어 과거 기사는 관련도순으로 찾는다. */
    static final String SORT_DATE = "date";
    static final Set<String> SORTS = Set.of(SORT_DATE, "sim");
    static final int DISPLAY = 30;
    /** 사용자별 1분에 허용하는 검색 · 고르기 수. 네이버 API 호출량을 지킨다. */
    static final int SEARCH_PER_MINUTE = 10;
    static final int PIN_PER_MINUTE = 20;
    /** 한 번에 조회할 썸네일 주소 수 상한과 사용자별 1분 허용 수(#821). 한 번 호출이 원문 페이지 여럿을 받으므로 막는다. */
    static final int THUMBNAILS_MAX = 50;
    static final int THUMBNAILS_PER_MINUTE = 20;
    static final Duration WINDOW = Duration.ofMinutes(1);
    /** 같은 회사 · 검색어를 다시 부르지 않고 돌려주는 시간과 최대 개수. */
    static final Duration CACHE_TTL = Duration.ofSeconds(60);
    static final int CACHE_MAX = 300;
    static final String PIN_NOTE = "고른 기사는 다음 데이터 적재 뒤 자료 검색과 카드에서 열 수 있어요.";

    private final NewsLiveClient client;
    private final Map<String, String> corpCodes;
    /** 검색어에서 회사를 찾는 대응(소문자 낱말 → 짧은 이름). 공용 문서 검색과 같은 설정을 쓴다(#799). */
    private final Map<String, String> aliasToName;
    private final Clock clock;
    private final Map<String, Deque<Instant>> calls = new ConcurrentHashMap<>();
    private final Map<String, Cached> cache = new LinkedHashMap<>(16, 0.75f, true);

    public NewsLiveService(NewsLiveClient client, DataSyncProperties dataSync, Clock clock) {
        this.client = client;
        Map<String, String> codes = new LinkedHashMap<>();
        dataSync.companyNames().forEach((code, name) -> codes.put(name, code));
        this.corpCodes = Map.copyOf(codes);
        this.aliasToName = dataSync.aliasToName();
        this.clock = clock;
    }

    /**
     * 네이버 뉴스를 그 자리에서 찾는다. 로그인한 사용자 모두.
     *
     * @param sort 정렬. {@code date}(최신순, 비우면 이것) · {@code sim}(관련도순, 과거 기사 찾기, #733)
     * @throws BusinessException 회사가 목록 밖이거나 검색어가 비었거나 100자를 넘거나 정렬이 목록 밖이면 {@code C001}, 요청이 잦으면
     *                           {@code D003}, 쓸 수 없으면(수집 서버 · 네이버 키 · 호출 실패) {@code D002}
     */
    public NewsLiveSearchResponse search(Long userId, String company, String query, String sort) {
        String q = query == null ? "" : query.strip();
        if (q.isEmpty() || q.codePointCount(0, q.length()) > QUERY_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "검색어는 1~" + QUERY_MAX + "자로 입력해 주세요.");
        }
        String order = sort == null || sort.isBlank() ? SORT_DATE : sort.strip();
        if (!SORTS.contains(order)) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "정렬은 date(최신순), sim(관련도순) 중 하나여야 합니다.");
        }
        // 회사: 요청에 있으면 그 값(목록 밖이면 C001), 없으면 검색어에서 찾는다. 못 찾으면 네이버를 부르지 않고 비워 돌려준다(#799).
        String resolved = resolveCompany(company, q);
        if (resolved == null) {
            return new NewsLiveSearchResponse(null, List.of());
        }
        String corp = corpCodes.get(resolved);
        String key = corp + "|" + order + "|" + q;
        List<NewsLiveCard> cached = cached(key);
        if (cached != null) {
            return new NewsLiveSearchResponse(resolved, cached);
        }
        requireRate("search:" + userId, SEARCH_PER_MINUTE);
        try {
            List<NewsLiveCard> items = client.search(q, corp, DISPLAY, order);
            remember(key, items);
            return new NewsLiveSearchResponse(resolved, items);
        } catch (NewsLiveException e) {
            throw translate(e);
        }
    }

    /**
     * 검색 대상 회사(짧은 이름)를 정한다. 요청 {@code company}가 있으면 그 값을 쓰고 목록 밖이면 {@code C001}로 거절한다.
     * 없으면 검색어(q)에서 회사 별칭을 찾아 돌려주고, 못 찾으면 {@code null}이다(#799, #734 B안).
     */
    private String resolveCompany(String company, String query) {
        if (company != null && !company.isBlank()) {
            String c = company.strip();
            if (!COMPANIES.contains(c) || corpCodes.get(c) == null) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "회사는 SKT, KT, LGU+, SKB 중 하나여야 합니다.");
            }
            return c;
        }
        for (String word : query.toLowerCase(java.util.Locale.ROOT).replace("lg u+", "lgu+").split("\\s+")) {
            String name = aliasToName.get(word);
            if (name != null) {
                return name;
            }
        }
        return null;
    }

    /**
     * 고른 기사를 다음 적재 배치에서 판에 넣도록 남긴다. 로그인한 사용자 모두. 같은 기사를 다시 골라도 같은 원본을 덮어쓸 뿐이다.
     *
     * @throws BusinessException 회사가 목록 밖이거나 검색어가 앞뒤 공백을 뺀 뒤 100자를 넘거나 기사가 맞지 않으면(주소 없음 · 목록 밖
     *                           언론사) {@code C001}, 요청이 잦으면
     *                           {@code D003}, 쓸 수 없으면 {@code D002}
     */
    public NewsPinResponse pin(Long userId, NewsPinRequest request) {
        String corp = corpCodeOf(request.company());
        String query = request.query() == null ? "" : request.query().strip();
        if (query.codePointCount(0, query.length()) > QUERY_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "검색어는 " + QUERY_MAX + "자 이하로 입력해 주세요.");
        }
        requireRate("pin:" + userId, PIN_PER_MINUTE);
        try {
            String articleId = client.pin(corp, query, request.item()).articleId();
            // 누가 어떤 기사를 골랐는지는 지금 로그로만 남긴다(document.md 12장 N5)
            log.info("기사를 골랐다: userId={}, company={}, articleId={}", userId, request.company(), articleId);
            return new NewsPinResponse("news:" + articleId, PIN_NOTE);
        } catch (NewsLiveException e) {
            throw translate(e);
        }
    }

    /**
     * 실시간 검색 결과 기사 주소에서 썸네일을 찾는다(#820·#821). 로그인한 사용자 모두. 저장하지 않는다.
     *
     * <p>SSRF 방어: 요청 주소 중 http(s)이고 호스트 이름이 공개 도메인 모양인 것만 ingestion-worker에 넘긴다(주소 문자열만
     * 보고 DNS로 실제 IP를 확인하지는 않는다). 실제로 받아 올 곳은 ingestion-worker가 목록 언론사로 최종 가린다(언론사
     * 목록은 거기에만 있다). 걸러진 주소는 넘기지 않고 {@code imageUrl}을 {@code null}로 둔다.
     *
     * <p>썸네일은 없어도 목록을 쓸 수 있어야 하므로, 내부 호출이 실패하거나 시간을 넘기면 오류를 올리지 않고 모두
     * {@code null}로 돌려준다. 요청 주소 순서를 지키고 같은 주소는 한 번만 담는다.
     *
     * @throws BusinessException 주소가 비었거나 {@code THUMBNAILS_MAX}개를 넘으면 {@code C001}, 요청이 잦으면 {@code D003}
     */
    public NewsThumbnailsResponse thumbnails(Long userId, List<String> urls) {
        if (urls == null || urls.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "기사 주소를 1개 이상 넣어 주세요.");
        }
        List<String> unique = urls.stream().map(u -> u == null ? "" : u.strip()).filter(u -> !u.isEmpty())
                .distinct().toList();
        if (unique.size() > THUMBNAILS_MAX) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "기사 주소는 " + THUMBNAILS_MAX + "개 이하로 넣어 주세요.");
        }
        // 빈도 제한은 걸러진 주소와 관계없이 요청마다 센다(거부된 주소만 보내도 제한을 피하지 못하게)
        requireRate("thumbnails:" + userId, THUMBNAILS_PER_MINUTE);
        List<String> safe = unique.stream().filter(NewsLiveService::isSafeArticleUrl).toList();
        Map<String, String> found = new HashMap<>();
        if (!safe.isEmpty()) {
            try {
                for (NewsThumbnail t : client.thumbnails(safe)) {
                    found.put(t.url(), t.imageUrl());
                }
            } catch (NewsLiveException e) {
                // 썸네일은 없어도 목록은 쓸 수 있다. 실패·시간 초과면 모두 null로 돌려준다(오류를 올리지 않는다)
                log.warn("실시간 검색 썸네일 조회 실패: kind={}", e.kind());
            }
        }
        return new NewsThumbnailsResponse(unique.stream().map(u -> new NewsThumbnail(u, found.get(u))).toList());
    }

    /**
     * ingestion-worker에 넘겨도 되는 주소 모양인지(SSRF 방어 첫 겹). http(s)이고 호스트 이름이 공개 도메인 모양일 때만 참이다.
     * IP 주소·localhost·내부망 이름(.local·.internal 등, 끝의 점을 뗀 뒤 비교)·사용자 정보가 든 주소는 거른다.
     * 문자열 검사라 DNS가 사설 IP로 풀리는 이름은 막지 못한다. 그 막음은 ingestion-worker의 언론사 목록 검사가 맡는다.
     */
    static boolean isSafeArticleUrl(String url) {
        URI uri;
        try {
            uri = URI.create(url);
        } catch (IllegalArgumentException e) {
            return false;
        }
        String scheme = uri.getScheme();
        if (scheme == null || !(scheme.equalsIgnoreCase("http") || scheme.equalsIgnoreCase("https"))) {
            return false;
        }
        if (uri.getUserInfo() != null) {  // user@host 형태 거절(다른 호스트로 보이게 하는 수법)
            return false;
        }
        String host = uri.getHost();
        if (host == null || host.isBlank()) {  // 호스트 없음(또는 getHost가 못 읽는 모양)
            return false;
        }
        // 끝의 점(FQDN 표기, localhost. 등)을 떼고 비교한다. 떼고 나서 비면 거절
        String h = host.toLowerCase(Locale.ROOT).replaceAll("\\.+$", "");
        if (h.isEmpty()) {
            return false;
        }
        if (h.equals("localhost") || h.endsWith(".localhost") || h.endsWith(".local") || h.endsWith(".internal")) {
            return false;
        }
        if (h.startsWith("[") || h.indexOf(':') >= 0 || h.matches("\\d{1,3}(\\.\\d{1,3}){3}")) {  // IP 리터럴
            return false;
        }
        return h.contains(".");  // 점 없는 단일 이름(내부 호스트)도 거른다
    }

    private String corpCodeOf(String company) {
        String c = company == null ? "" : company.strip();
        String code = corpCodes.get(c);
        if (!COMPANIES.contains(c) || code == null) {
            throw new BusinessException(ErrorCode.INVALID_INPUT, "회사는 SKT, KT, LGU+, SKB 중 하나여야 합니다.");
        }
        return code;
    }

    /** 1분 창 안의 요청 수를 세어 넘으면 거절한다. */
    private void requireRate(String key, int limit) {
        Instant now = clock.instant();
        Deque<Instant> window = calls.computeIfAbsent(key, k -> new ArrayDeque<>());
        synchronized (window) {
            while (!window.isEmpty() && !window.peekFirst().isAfter(now.minus(WINDOW))) {
                window.pollFirst();
            }
            if (window.size() >= limit) {
                throw new BusinessException(ErrorCode.NEWS_LIVE_TOO_MANY);
            }
            window.addLast(now);
        }
    }

    private List<NewsLiveCard> cached(String key) {
        synchronized (cache) {
            Cached c = cache.get(key);
            if (c == null) {
                return null;
            }
            if (c.at().plus(CACHE_TTL).isBefore(clock.instant())) {
                cache.remove(key);
                return null;
            }
            return c.items();
        }
    }

    private void remember(String key, List<NewsLiveCard> items) {
        synchronized (cache) {
            cache.put(key, new Cached(items, clock.instant()));
            while (cache.size() > CACHE_MAX) {
                cache.remove(cache.keySet().iterator().next());
            }
        }
    }

    private static BusinessException translate(NewsLiveException e) {
        return e.kind() == NewsLiveException.Kind.INVALID
                ? new BusinessException(ErrorCode.INVALID_INPUT, e.getMessage())
                : new BusinessException(ErrorCode.NEWS_LIVE_UNAVAILABLE, e.getMessage());
    }

    private record Cached(List<NewsLiveCard> items, Instant at) {
    }
}
