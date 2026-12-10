package com.telescope.research.infra.python;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;

/**
 * 로컬·테스트용 가짜 구현(#686). 네이버를 부르지 않고 검색어로 가짜 기사 두 건을 만든다. 글에 가짜임을 밝힌다.
 */
public class NewsLiveClientStub implements NewsLiveClient {

    static final String FAKE_NOTICE = "가짜 결과입니다(NewsLiveClientStub). 실제 네이버 검색이 아닙니다.";

    private final Map<String, String> companyNames;

    /**
     * @param companyNames DART 고유번호 → 회사 짧은 이름({@code app.datasync.company-names}). 가짜 카드의 {@code company}를
     *                     실제 구현처럼 검색한 회사로 채운다. 없는 고유번호는 빈 글자다
     */
    public NewsLiveClientStub(Map<String, String> companyNames) {
        this.companyNames = Map.copyOf(companyNames);
    }

    /** {@inheritDoc} */
    @Override
    public List<NewsLiveCard> search(String query, String corpCode, int display, String sort) {
        // 관련도순(#733)은 과거 기사가 섞이는 것을 보이도록 1년 전 · 2년 전 날짜로 만든다
        boolean sim = "sim".equals(sort);
        String company = companyNames.getOrDefault(corpCode, "");
        return List.of(1, 2).stream().limit(display).map(n -> {
            String url = "https://news.example/" + corpCode + "/" + (sim ? "sim/" : "") + n;
            String date = (sim ? LocalDate.now().minusYears(n) : LocalDate.now()).toString();
            return new NewsLiveCard("news:" + key(url), "news", company, query + " 관련 가짜 기사 " + n, "가짜 언론사", date,
                    null, FAKE_NOTICE, url, Map.of("title", query + " 관련 가짜 기사 " + n, "originallink", url));
        }).toList();
    }

    /** {@inheritDoc} 아무것도 저장하지 않고 주소로 만든 키를 돌려준다. */
    @Override
    public String pin(String corpCode, String query, Map<String, Object> item) {
        Object url = item.getOrDefault("originallink", item.get("link"));
        if (!(url instanceof String s) || s.isBlank()) {
            throw new NewsLiveException(NewsLiveException.Kind.INVALID, "기사 주소가 없습니다", null);
        }
        return key(s);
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
