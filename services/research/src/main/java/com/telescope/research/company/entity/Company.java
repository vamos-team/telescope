package com.telescope.research.company.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.DynamicUpdate;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.util.List;

/**
 * 대상 회사 한 곳(#899, {@code docs/backend/company-master.md} 3장). research가 쓰는 회사 목록의 단일 원본이다.
 * 관리자가 추가·수정·끄기를 한다(#902). 고유번호와 짧은 이름은 만든 뒤 바꾸지 않고, 지우지 않는다.
 */
@Getter
@Entity
@Table(name = "company")
// 바뀐 칸만 UPDATE한다. 두 관리자가 같은 회사를 동시에 고칠 때, 한쪽이 바꾸지 않은 칸(예: 다른 쪽이 끈 enabled)을
// 읽을 때의 값으로 되돌려 쓰지 않게 한다(PR #907 리뷰). 같은 칸을 동시에 바꾸면 마지막 저장이 남는다
@DynamicUpdate
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Company extends BaseTimeEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** DART 고유번호(8자리). 수집·적재·조회의 식별자. */
    @Column(nullable = false, updatable = false, length = 8)
    private String corpCode;

    /** 화면·저장 데이터의 회사 키(예: SKT). 기존 결과와 이어지도록 만든 뒤 바꾸지 않는다. */
    @Column(nullable = false, updatable = false, length = 20)
    private String shortName;

    /** 정식 이름(예: SK텔레콤). */
    @Column(nullable = false, length = 100)
    private String name;

    /** 종목코드(6자리). 비상장이면 비어 있다. */
    @Column(length = 6)
    private String stockCode;

    /** 검색어에서 이 회사를 가리키는 추가 별칭. 짧은 이름 자신은 넣지 않는다. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private List<String> aliases;

    /** 수집기가 네이버 뉴스를 찾을 검색어. 비면 수집기가 정식 이름을 쓴다(#902). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(nullable = false)
    private List<String> newsQueries;

    /** 업종(#917). 관리자가 정해진 목록에서 고른다. */
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 30)
    private Industry industry;

    /** 목록 순서(작을수록 앞). */
    @Column(nullable = false)
    private int displayOrder;

    /** 적재·화면 대상인지. 끈 회사는 다음 적재부터 빠지지만 이름 대응에는 남는다. */
    @Column(nullable = false)
    private boolean enabled;

    /** 마지막으로 바꾼 관리자. 마이그레이션이 넣은 행은 비어 있다. */
    private Long updatedBy;

    /** 새 회사를 켠 상태로 만든다. 값 검증은 서비스가 먼저 한다. */
    public static Company create(String corpCode, String shortName, String name, String stockCode, List<String> aliases,
                                 List<String> newsQueries, Industry industry, int displayOrder, Long createdBy) {
        Company company = new Company();
        company.industry = industry;
        company.corpCode = corpCode;
        company.shortName = shortName;
        company.name = name;
        company.stockCode = stockCode;
        company.aliases = List.copyOf(aliases);
        company.newsQueries = List.copyOf(newsQueries);
        company.displayOrder = displayOrder;
        company.enabled = true;
        company.updatedBy = createdBy;
        return company;
    }

    /** 이름을 바꾼다. */
    public void rename(String name, Long by) {
        this.name = name;
        this.updatedBy = by;
    }

    /** 종목코드를 바꾼다. 비상장으로 바꾸려면 {@code null}. */
    public void changeStockCode(String stockCode, Long by) {
        this.stockCode = stockCode;
        this.updatedBy = by;
    }

    /** 검색 별칭을 바꾼다. */
    public void changeAliases(List<String> aliases, Long by) {
        this.aliases = List.copyOf(aliases);
        this.updatedBy = by;
    }

    /** 뉴스 검색어를 바꾼다. */
    public void changeNewsQueries(List<String> newsQueries, Long by) {
        this.newsQueries = List.copyOf(newsQueries);
        this.updatedBy = by;
    }

    /** 업종을 바꾼다(#917). */
    public void changeIndustry(Industry industry, Long by) {
        this.industry = industry;
        this.updatedBy = by;
    }

    /** 켜거나 끈다. 끈 회사는 다음 적재부터 빠진다. */
    public void changeEnabled(boolean enabled, Long by) {
        this.enabled = enabled;
        this.updatedBy = by;
    }

    /** 목록 순서를 바꾼다. */
    public void changeDisplayOrder(int displayOrder, Long by) {
        this.displayOrder = displayOrder;
        this.updatedBy = by;
    }
}
