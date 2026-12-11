package com.telescope.research.company.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.company.dto.CompanyAdminResponse;
import com.telescope.research.company.dto.CompanyCreateRequest;
import com.telescope.research.company.dto.CompanyCreatedResponse;
import com.telescope.research.company.dto.CompanyUpdateRequest;
import com.telescope.research.company.dto.IndustryResponse;
import com.telescope.research.company.entity.Company;
import com.telescope.research.company.entity.Industry;
import com.telescope.research.company.repository.CompanyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * 관리자 대상 회사 추가·수정·끄기(#902, {@code docs/backend/company-master.md} 4장).
 *
 * <ul>
 *   <li>DART 고유번호·짧은 이름은 고유하고 만든 뒤 바꾸지 않는다. 지우기는 없고 끄기만 한다.</li>
 *   <li>별칭은 다른 회사의 짧은 이름·별칭과 겹치지 않아야 한다. 겹치면 검색어가 두 회사로 갈린다. 꺼진 회사와도 비교한다
 *       (다시 켜는 순간 겹치지 않게).</li>
 *   <li>바뀐 목록은 다음 호출부터 바로 쓰인다({@link JpaCompanyCatalog}는 캐시하지 않는다). 적재는 다음 실행부터 따른다.</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
public class CompanyAdminService {

    /** 회사를 추가할 때 관리자에게 보이는 안내(설계 2장 "회사를 추가하기 전에 확인한다"). 화면(#903)도 같은 문구를 쓴다. */
    public static final String ADD_NOTICE = "회사를 추가하면 데이터 적재 시간이 늘고 CPU를 더 씁니다. "
            + "적재 시간이 실행 상한(4시간) 안에 끝나는지, CPU 여유가 있는지 확인한 뒤 추가하세요. "
            + "다음 예약 적재(03:00)부터 들어갑니다.";
    static final int LIST_MAX = 20;
    static final int ITEM_MAX = 50;
    static final int SHORT_NAME_MAX = 20;
    static final int NAME_MAX = 100;
    /** 목록 순서 상한. 넘으면 새 회사를 맨 뒤에 둘 때(가장 큰 순서 + 1) 정수가 넘칠 수 있어 막는다(PR #907 리뷰). */
    static final int DISPLAY_ORDER_MAX = 9_999;
    private static final Pattern CORP_CODE = Pattern.compile("\\d{8}");
    private static final Pattern STOCK_CODE = Pattern.compile("\\d{6}");
    /** 짧은 이름은 공백·쉼표 없이(쉼표로 이어 쓰는 문구·설정과 섞이지 않게). */
    private static final Pattern SHORT_NAME = Pattern.compile("[^\\s,]{1," + SHORT_NAME_MAX + "}");

    private final CompanyRepository repository;

    /** 모든 회사(꺼진 회사 포함)를 목록 순서대로. 관리 화면용. */
    @Transactional(readOnly = true)
    public List<CompanyAdminResponse> listAll() {
        return repository.findAllByOrderByDisplayOrderAscIdAsc().stream().map(CompanyAdminResponse::from).toList();
    }

    /**
     * 회사를 켠 상태로 맨 뒤에 추가한다.
     *
     * @throws BusinessException 형식이 틀리면 {@code C001}, 고유번호·짧은 이름이 이미 있거나 별칭이 다른 회사와 겹치면 {@code C004}
     */
    @Transactional
    public CompanyCreatedResponse create(Long adminId, CompanyCreateRequest request) {
        String corpCode = requireCorpCode(request.corpCode());
        String shortName = requireShortName(request.shortName());
        String name = requireName(request.name());
        String stockCode = optionalStockCode(request.stockCode());
        List<String> aliases = aliases(request.aliases(), shortName);
        List<String> newsQueries = items(request.newsQueries(), "newsQueries");
        Industry industry = request.industry() == null ? Industry.DEFAULT : industry(request.industry());

        List<Company> others = repository.findAllByOrderByDisplayOrderAscIdAsc();
        for (Company c : others) {
            if (c.getCorpCode().equals(corpCode)) {
                throw duplicate("이미 있는 DART 고유번호입니다: " + corpCode);
            }
            if (c.getShortName().equalsIgnoreCase(shortName)) {
                throw duplicate("이미 있는 회사 이름(짧은 이름)입니다: " + c.getShortName());
            }
        }
        requireNoCollision(shortName, aliases, others);

        int last = repository.maxDisplayOrder();
        if (last >= DISPLAY_ORDER_MAX) {
            throw invalid("displayOrder: 목록 순서가 상한(" + DISPLAY_ORDER_MAX + ")에 닿았습니다. 순서를 먼저 정리해 주세요.");
        }
        Company company = Company.create(corpCode, shortName, name, stockCode, aliases, newsQueries, industry, last + 1,
                adminId);
        try {
            repository.saveAndFlush(company);
        } catch (DataIntegrityViolationException e) {
            // 동시에 같은 회사를 추가한 경우. 앞 확인과 같은 뜻으로 답한다
            throw duplicate("이미 있는 회사입니다: " + corpCode);
        }
        return new CompanyCreatedResponse(CompanyAdminResponse.from(company), ADD_NOTICE);
    }

    /**
     * 회사를 고친다. 비운 칸은 바꾸지 않는다.
     *
     * @throws BusinessException 회사가 없으면 {@code C002}, 형식이 틀리면 {@code C001}, 별칭이 다른 회사와 겹치면 {@code C004}
     */
    @Transactional
    public CompanyAdminResponse update(Long adminId, String corpCode, CompanyUpdateRequest request) {
        Company company = repository.findByCorpCode(CompanyText.clean(corpCode))
                .orElseThrow(() -> new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "회사를 찾을 수 없습니다: " + corpCode));
        if (request.name() != null) {
            company.rename(requireName(request.name()), adminId);
        }
        if (request.stockCode() != null) {
            company.changeStockCode(optionalStockCode(request.stockCode()), adminId);
        }
        if (request.aliases() != null) {
            List<String> aliases = aliases(request.aliases(), company.getShortName());
            List<Company> others = repository.findAllByOrderByDisplayOrderAscIdAsc().stream()
                    .filter(c -> !c.getId().equals(company.getId())).toList();
            requireNoCollision(company.getShortName(), aliases, others);
            company.changeAliases(aliases, adminId);
        }
        if (request.newsQueries() != null) {
            company.changeNewsQueries(items(request.newsQueries(), "newsQueries"), adminId);
        }
        if (request.industry() != null) {
            company.changeIndustry(industry(request.industry()), adminId);
        }
        if (request.enabled() != null) {
            company.changeEnabled(request.enabled(), adminId);
        }
        if (request.displayOrder() != null) {
            if (request.displayOrder() < 1 || request.displayOrder() > DISPLAY_ORDER_MAX) {
                throw invalid("displayOrder: 1~" + DISPLAY_ORDER_MAX + "이어야 합니다.");
            }
            company.changeDisplayOrder(request.displayOrder(), adminId);
        }
        repository.flush();
        return CompanyAdminResponse.from(company);
    }

    /** 새 회사의 짧은 이름·별칭이 다른 회사의 짧은 이름·별칭과 겹치지 않는지(소문자로 비교). */
    private static void requireNoCollision(String shortName, List<String> aliases, List<Company> others) {
        Map<String, String> taken = new HashMap<>();
        for (Company c : others) {
            taken.put(c.getShortName().toLowerCase(Locale.ROOT), c.getShortName());
            for (String alias : c.getAliases()) {
                taken.put(alias.toLowerCase(Locale.ROOT), c.getShortName());
            }
        }
        List<String> mine = new ArrayList<>();
        mine.add(shortName);
        mine.addAll(aliases);
        for (String word : mine) {
            String owner = taken.get(word.toLowerCase(Locale.ROOT));
            if (owner != null) {
                throw duplicate("'" + word + "'은(는) 이미 " + owner + "의 이름이나 별칭입니다.");
            }
        }
    }

    private static String requireCorpCode(String value) {
        String v = CompanyText.clean(value);
        if (!CORP_CODE.matcher(v).matches()) {
            throw invalid("corpCode: DART 고유번호는 숫자 8자리입니다.");
        }
        return v;
    }

    private static String requireShortName(String value) {
        String v = CompanyText.clean(value);
        if (!SHORT_NAME.matcher(v).matches()) {
            throw invalid("shortName: 공백·쉼표 없이 1~" + SHORT_NAME_MAX + "자입니다.");
        }
        return v;
    }

    private static String requireName(String value) {
        String v = CompanyText.clean(value);
        if (v.isEmpty() || v.length() > NAME_MAX) {
            throw invalid("name: 1~" + NAME_MAX + "자입니다.");
        }
        return v;
    }

    /** 비어 있으면 비상장({@code null}), 있으면 숫자 6자리. */
    private static String optionalStockCode(String value) {
        String v = CompanyText.clean(value);
        if (v.isEmpty()) {
            return null;
        }
        if (!STOCK_CODE.matcher(v).matches()) {
            throw invalid("stockCode: 종목코드는 숫자 6자리입니다.");
        }
        return v;
    }

    /** 별칭: 공백·중복(대소문자 무시)·짧은 이름 자신을 빼고 소문자로 둔다(검색은 소문자로 비교한다). */
    private static List<String> aliases(List<String> values, String shortName) {
        Set<String> out = new LinkedHashSet<>();
        for (String v : items(values, "aliases")) {
            String lower = v.toLowerCase(Locale.ROOT);
            if (!lower.equals(shortName.toLowerCase(Locale.ROOT))) {
                out.add(lower);
            }
        }
        return List.copyOf(out);
    }

    /** 목록 칸: 앞뒤 공백·빈 값·중복을 빼고, 개수·길이 상한을 확인한다. */
    private static List<String> items(List<String> values, String field) {
        if (values == null) {
            return List.of();
        }
        Set<String> out = new LinkedHashSet<>();
        for (String v : values) {
            String s = CompanyText.clean(v);
            if (s.isEmpty()) {
                continue;
            }
            if (s.length() > ITEM_MAX) {
                throw invalid(field + ": 항목은 " + ITEM_MAX + "자 이하입니다.");
            }
            out.add(s);
        }
        if (out.size() > LIST_MAX) {
            throw invalid(field + ": 최대 " + LIST_MAX + "개입니다.");
        }
        return List.copyOf(out);
    }

    /** 업종 코드를 읽는다(#917). 목록 밖이면 {@code C001}. 앞뒤 공백은 지운다. */
    private static Industry industry(String value) {
        String code = CompanyText.clean(value);
        return Industry.of(code).orElseThrow(() -> invalid("industry: 업종 목록에 없는 값입니다: " + code));
    }

    /** 고를 수 있는 업종 목록(목록 순서). 관리자 화면의 선택 상자가 쓴다. */
    public static List<IndustryResponse> industries() {
        return Arrays.stream(Industry.values()).map(IndustryResponse::from).toList();
    }

    private static BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_INPUT, message);
    }

    private static BusinessException duplicate(String message) {
        return new BusinessException(ErrorCode.DUPLICATE_VALUE, message);
    }
}
