package com.telescope.research.company.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.company.dto.CompanyIrLinkRequest;
import com.telescope.research.company.dto.CompanyIrLinkResponse;
import com.telescope.research.company.entity.Company;
import com.telescope.research.company.entity.CompanyIrLink;
import com.telescope.research.company.repository.CompanyIrLinkRepository;
import com.telescope.research.company.repository.CompanyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.net.URI;
import java.net.URISyntaxException;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * 회사·분기별 IR 링크 관리(#914, {@code docs/backend/company-master.md} 6장). 관리자만 부른다(컨트롤러가 막는다).
 * 바꾸면 다음 적재 요청부터 {@code irLinks}에 실린다. 링크가 PDF인지는 수집기가 받은 내용으로 확인한다(#915).
 */
@Service
@RequiredArgsConstructor
public class CompanyIrLinkService {

    static final int URL_MAX = 2048;
    private static final Pattern FISCAL_PERIOD = Pattern.compile("\\d{4}Q[1-4]");

    private final CompanyRepository companies;
    private final CompanyIrLinkRepository links;

    /**
     * 회사의 링크를 분기 순서대로 돌려준다.
     *
     * @throws BusinessException 회사가 없으면 {@code C002}
     */
    @Transactional(readOnly = true)
    public List<CompanyIrLinkResponse> list(String corpCode) {
        return links.findAllByCompanyIdOrderByFiscalPeriodAsc(company(corpCode).getId()).stream()
                .map(CompanyIrLinkResponse::from).toList();
    }

    /**
     * 링크를 추가한다.
     *
     * @throws BusinessException 회사가 없으면 {@code C002}, 형식이 틀리면 {@code C001}, 그 분기 링크가 이미 있으면 {@code C004}
     */
    @Transactional
    public CompanyIrLinkResponse create(Long adminId, String corpCode, CompanyIrLinkRequest request) {
        Company company = company(corpCode);
        String period = fiscalPeriod(request.fiscalPeriod());
        String url = url(request.url());
        LocalDate published = publishedDate(request.publishedDate());
        if (links.findByCompanyIdAndFiscalPeriod(company.getId(), period).isPresent()) {
            throw duplicate(period);
        }
        CompanyIrLink link = CompanyIrLink.create(company.getId(), period, url, published, adminId);
        try {
            links.saveAndFlush(link);
        } catch (DataIntegrityViolationException e) {
            throw duplicate(period);   // 같은 분기를 동시에 넣은 경우
        }
        return CompanyIrLinkResponse.from(link);
    }

    /**
     * 링크의 주소·발표일을 고친다. 비운 칸은 바꾸지 않는다. 분기는 바꾸지 않는다(다른 분기는 새로 넣는다).
     *
     * @throws BusinessException 회사·링크가 없으면 {@code C002}, 형식이 틀리면 {@code C001}
     */
    @Transactional
    public CompanyIrLinkResponse update(Long adminId, String corpCode, String fiscalPeriod, CompanyIrLinkRequest request) {
        CompanyIrLink link = link(corpCode, fiscalPeriod);
        if (request.url() != null) {
            link.changeUrl(url(request.url()), adminId);
        }
        if (request.publishedDate() != null) {
            link.changePublishedDate(publishedDate(request.publishedDate()), adminId);
        }
        links.flush();
        return CompanyIrLinkResponse.from(link);
    }

    /**
     * 링크를 지운다. 이미 받은 PDF와 판의 문서는 그대로 남고, 다음 적재부터 그 분기는 사이트 수집기(지금 3사) 또는 수집 없음으로 돌아간다.
     *
     * @throws BusinessException 회사·링크가 없으면 {@code C002}
     */
    @Transactional
    public void delete(String corpCode, String fiscalPeriod) {
        links.delete(link(corpCode, fiscalPeriod));
    }

    private Company company(String corpCode) {
        return companies.findByCorpCode(CompanyText.clean(corpCode))
                .orElseThrow(() -> new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "회사를 찾을 수 없습니다: " + corpCode));
    }

    private CompanyIrLink link(String corpCode, String fiscalPeriod) {
        Company company = company(corpCode);
        String period = CompanyText.clean(fiscalPeriod).toUpperCase(Locale.ROOT);
        return links.findByCompanyIdAndFiscalPeriod(company.getId(), period)
                .orElseThrow(() -> new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "IR 링크를 찾을 수 없습니다: " + period));
    }

    /** 분기 형식(YYYYQn). 소문자 q도 받아 대문자로 저장한다. */
    static String fiscalPeriod(String value) {
        String v = value == null ? "" : CompanyText.clean(value).toUpperCase(Locale.ROOT);
        if (!FISCAL_PERIOD.matcher(v).matches()) {
            throw invalid("fiscalPeriod: YYYYQn 형식이어야 합니다(예: 2025Q3).");
        }
        return v;
    }

    /** http·https 주소, 호스트가 있고 2,048자 이하. PDF인지는 수집기가 받은 내용으로 본다(#915). */
    static String url(String value) {
        String v = value == null ? "" : CompanyText.clean(value);
        if (v.isEmpty() || v.length() > URL_MAX) {
            throw invalid("url: 1~" + URL_MAX + "자여야 합니다.");
        }
        try {
            URI uri = new URI(v);
            String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
            if (!(scheme.equals("http") || scheme.equals("https")) || uri.getHost() == null) {
                throw invalid("url: http 또는 https 주소여야 합니다.");
            }
        } catch (URISyntaxException e) {
            throw invalid("url: 주소 형식이 올바르지 않습니다.");
        }
        return v;
    }

    /** 발표일(yyyy-MM-dd). 기준 시점 필터에 쓰여 필수다. */
    static LocalDate publishedDate(String value) {
        if (value == null || CompanyText.isBlank(value)) {
            throw invalid("publishedDate: 발표일이 필요합니다(yyyy-MM-dd).");
        }
        try {
            return LocalDate.parse(CompanyText.clean(value));
        } catch (DateTimeParseException e) {
            throw invalid("publishedDate: yyyy-MM-dd 형식이어야 합니다.");
        }
    }

    private static BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_INPUT, message);
    }

    private static BusinessException duplicate(String period) {
        return new BusinessException(ErrorCode.DUPLICATE_VALUE, "이미 그 분기의 IR 링크가 있습니다: " + period);
    }
}
