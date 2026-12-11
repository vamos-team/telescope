package com.telescope.research.company.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.util.List;

/**
 * 대상 회사 한 곳(#899, {@code docs/backend/company-master.md} 3장). research가 쓰는 회사 목록의 단일 원본이다.
 * 1단계에서는 마이그레이션이 넣은 행을 읽기만 한다(추가·수정은 2단계).
 */
@Getter
@Entity
@Table(name = "company")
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

    /** 목록 순서(작을수록 앞). */
    @Column(nullable = false)
    private int displayOrder;

    /** 적재·화면 대상인지. 끈 회사는 다음 적재부터 빠지지만 이름 대응에는 남는다. */
    @Column(nullable = false)
    private boolean enabled;
}
