package com.telescope.research.filing.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;

/**
 * 주석 번호로 주석 표를 찾는 조건(#418).
 *
 * @param rceptNo 접수번호 14자리
 * @param noteNo  주석 번호. {@code 12}, {@code 15-1}처럼 문자열 그대로 비교한다
 * @param basis   {@code 연결} 또는 {@code 별도}. 한 공시에 연결·별도 주석이 같은 번호로 있어 필요하다
 */
public record FilingNoteQuery(
        @NotNull @Pattern(regexp = "[0-9]{14}") String rceptNo,
        @NotNull @Pattern(regexp = "[0-9]{1,3}(-[0-9]{1,3})?") String noteNo,
        @NotNull @Pattern(regexp = "연결|별도") String basis
) {
}
