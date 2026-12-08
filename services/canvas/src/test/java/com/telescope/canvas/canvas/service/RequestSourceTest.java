package com.telescope.canvas.canvas.service;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import static org.assertj.core.api.Assertions.assertThat;

/** 캔버스 변경을 보낸 곳 판정(#561). 표시용이라 정해 둔 값만 받는다. */
class RequestSourceTest {

    @ParameterizedTest
    @CsvSource(nullValues = "NULL", value = {
            "stela, NULL, stela",
            "' Stela ', NULL, stela",          // 대소문자·앞뒤 공백은 맞춘다
            "web, stela/0.3.1, web",           // 헤더가 있으면 헤더를 따른다
            "bot, stela/0.3.1, web",           // 모르는 값은 web(화면에 임의 문자열이 나오지 않게)
            "'<script>', NULL, web",
            "'  ', stela/0.3.1, stela",        // 빈 헤더는 없는 것으로 보고 User-Agent를 본다
            "NULL, stela/0.3.1, stela",
            "NULL, 'Stela/1.0 (darwin)', stela",
            "NULL, 'Mozilla/5.0 stela/1.0', web",  // 앞머리가 stela/일 때만
            "NULL, NULL, web"})
    void 헤더가_먼저이고_없으면_User_Agent의_stela_머리를_본다(String header, String userAgent, String expected) {
        assertThat(RequestSource.resolve(header, userAgent)).isEqualTo(expected);
    }

    @Test
    void 헤더_이름은_X_Client_Source다() {
        assertThat(RequestSource.HEADER).isEqualTo("X-Client-Source");
    }
}
