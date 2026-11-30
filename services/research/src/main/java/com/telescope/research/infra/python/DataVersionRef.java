package com.telescope.research.infra.python;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

/**
 * 분석·예측에 쓸 재무 데이터 판(ai-contract 2.14 C4). 요청을 만든 순간의 활성 판이다.
 * retrieval이 {@code duckdbPath}의 판을 연다.
 *
 * @param id         {@code data_version.id}
 * @param duckdbPath 판 위치(운영은 S3 키 {@code duckdb/finance-<번호>.duckdb})
 */
public record DataVersionRef(
        @NotNull @Positive Long id,
        @NotBlank String duckdbPath
) {
}
