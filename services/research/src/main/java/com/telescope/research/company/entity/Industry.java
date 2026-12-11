package com.telescope.research.company.entity;

import java.util.Arrays;
import java.util.Optional;

/**
 * 회사 업종(#917, {@code docs/backend/company-master.md} 11.5). 관리자는 자유 입력 대신 이 목록에서 고른다(값이 갈라지지 않게).
 * 이름은 에이전트 프롬프트의 업종 전제("통신사 …")와 화면 표시에 쓴다.
 *
 * <p>처음 목록은 통신 하나다. 대상이 당분간 통신 3사라서, 다른 업종은 실제로 회사를 추가할 때 함께 넣는다. 금융업은 적재기가
 * 다루지 못해(설계 7.2) 넣지 않는다.
 */
public enum Industry {
    TELECOM("통신");

    /** 회사를 만들 때 업종을 고르지 않으면 쓰는 값. 지금 목록이 하나라 화면(#903)이 업종을 보내지 않아도 된다. */
    public static final Industry DEFAULT = TELECOM;

    private final String label;

    Industry(String label) {
        this.label = label;
    }

    /** 화면·프롬프트에 쓰는 이름(예: 통신). */
    public String label() {
        return label;
    }

    /** 코드값(예: TELECOM)으로 찾는다. 대소문자는 정확히 맞아야 한다. 없으면 비어 있다. */
    public static Optional<Industry> of(String code) {
        return Arrays.stream(values()).filter(i -> i.name().equals(code)).findFirst();
    }
}
