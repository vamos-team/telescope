package com.telescope.research.infra.python;

import java.util.function.Supplier;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;

/**
 * 로컬·테스트용 가짜 구현(#686). 네이버를 부르지 않고 검색어로 가짜 기사 두 건을 만든다. 글에 가짜임을 밝힌다.
 */
public class NewsLiveClientStub implements NewsLiveClient {

    static final String FAKE_NOTICE = "가짜 결과입니다(NewsLiveClientStub). 실제 네이버 검색이 아닙니다.";

    /** 가짜 고르기를 기억하는 최대 수. 오래 띄워도 메모리가 계속 늘지 않게 한다. */
    static final int MAX_PINNED = 500;
    private static final ZoneId KST = ZoneId.of("Asia/Seoul");

    private final Supplier<Map<String, String>> companyNames;
    /** 가짜로 고른 기사(기사 ID → 기사). 고른 기사 읽기(#758)가 돌려준다. */
    private final Map<String, NewsPinnedArticle> pinned = Collections.synchronizedMap(new LinkedHashMap<>() {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, NewsPinnedArticle> eldest) {
            return size() > MAX_PINNED;
        }
    });

    /**
     * @param companyNames DART 고유번호 → 회사 짧은 이름(회사 표, #899). 가짜 카드의 {@code company}를
     *                     실제 구현처럼 검색한 회사로 채운다. 없는 고유번호는 빈 글자다. 부를 때마다 읽는다
     */
    public NewsLiveClientStub(Supplier<Map<String, String>> companyNames) {
        this.companyNames = companyNames;
    }

    /** 정해진 대응으로 만든다(테스트). */
    public NewsLiveClientStub(Map<String, String> companyNames) {
        this(supplierOf(companyNames));
    }

    /** 고정된 대응을 돌려주는 공급자. 생성자 위임에서 람다 대상 형식을 정하려고 둔다. */
    private static Supplier<Map<String, String>> supplierOf(Map<String, String> companyNames) {
        Map<String, String> copy = Map.copyOf(companyNames);
        return () -> copy;
    }

    /** {@inheritDoc} */
    @Override
    public List<NewsLiveCard> search(String query, String corpCode, int display, String sort) {
        // 관련도순(#733)은 과거 기사가 섞이는 것을 보이도록 1년 전 · 2년 전 날짜로 만든다
        boolean sim = "sim".equals(sort);
        String company = companyNames.get().getOrDefault(corpCode, "");
        return List.of(1, 2).stream().limit(display).map(n -> {
            String url = "https://news.example/" + corpCode + "/" + (sim ? "sim/" : "") + n;
            LocalDate day = sim ? LocalDate.now(KST).minusYears(n) : LocalDate.now(KST);
            String pubDate = DateTimeFormatter.RFC_1123_DATE_TIME.format(day.atTime(9, 0).atZone(KST));
            return new NewsLiveCard("news:" + key(url), "news", company, query + " 관련 가짜 기사 " + n, "가짜 언론사",
                    day.toString(), null, FAKE_NOTICE, url,
                    Map.of("title", query + " 관련 가짜 기사 " + n, "originallink", url, "pubDate", pubDate,
                            "description", FAKE_NOTICE));
        }).toList();
    }

    /**
     * {@inheritDoc} 파일은 저장하지 않고 이 서버 메모리에만 기억한다. 발행일은 원본의 {@code pubDate}(KST 날짜)이고 없으면 {@code null}.
     */
    @Override
    public NewsPinned pin(String corpCode, String query, Map<String, Object> item) {
        Object url = item.getOrDefault("originallink", item.get("link"));
        if (!(url instanceof String s) || s.isBlank()) {
            throw new NewsLiveException(NewsLiveException.Kind.INVALID, "기사 주소가 없습니다", null);
        }
        String id = key(s);
        LocalDate published = publishedDate(item.get("pubDate"));
        if (published != null) {
            pinned.put(id, new NewsPinnedArticle(id, String.valueOf(item.getOrDefault("title", "")), "가짜 언론사", published, s,
                    item.get("description") instanceof String d ? d : null, null, null, List.of(corpCode), "[news:" + id + "]"));
        }
        return new NewsPinned(id, published);
    }

    /**
     * {@inheritDoc} 네이버를 부르지 않고 주소마다 가짜 썸네일을 만든다. 글로 가짜임을 밝히려 {@code example} 주소를 쓴다.
     */
    @Override
    public List<NewsThumbnail> thumbnails(List<String> urls) {
        return urls.stream()
                .map(url -> new NewsThumbnail(url, "https://img.example/" + key(url) + ".jpg"))
                .toList();
    }

    /** {@inheritDoc} 이 서버에서 가짜로 고른 기사만 돌려준다. */
    @Override
    public NewsPinnedLookup lookup(List<String> articleIds, LocalDate asOfDate) {
        List<NewsPinnedArticle> found = new ArrayList<>();
        List<String> missing = new ArrayList<>();
        for (String id : articleIds) {
            NewsPinnedArticle a = pinned.get(id);
            if (a == null || (asOfDate != null && a.publishedDate().isAfter(asOfDate))) {
                missing.add(id);
            } else {
                found.add(a);
            }
        }
        return new NewsPinnedLookup(found, missing);
    }

    private static LocalDate publishedDate(Object pubDate) {
        if (!(pubDate instanceof String s) || s.isBlank()) {
            return null;
        }
        try {
            return ZonedDateTime.parse(s, DateTimeFormatter.RFC_1123_DATE_TIME).withZoneSameInstant(KST).toLocalDate();
        } catch (DateTimeParseException e) {
            return null;
        }
    }

    private static String key(String url) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(url.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest).substring(0, 16);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
