package com.telescope.research.aisetting.controller;

import com.telescope.common.response.ApiResponse;
import com.telescope.research.aisetting.dto.AiKeyResponse;
import com.telescope.research.aisetting.service.AiSettingService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 설정 버전의 API 키 조회(#986, D1·D6, ai-contract 2.22). agent·ingestion-worker가 작업을 실행할 때 부른다.
 * {@code /internal} 아래라 내부 키({@code X-Internal-Api-Key})가 있어야 하고, 외부 Ingress로는 닿지 않는다. 경로 단위 NetworkPolicy는
 * 할 수 없어 조회마다 로그를 남긴다(D6).
 * 응답은 캐시하지 않게 하고, 키는 로그에 남기지 않는다.
 */
@RestController
@RequestMapping("/internal/v1/ai-settings")
@RequiredArgsConstructor
public class InternalAiSettingController {

    private final AiSettingService service;

    /** 버전의 제공자와 키 원문. 없는 버전·끈 버전·폐기된 키는 {@code 404} {@code C002}. */
    @GetMapping("/{version}/key")
    public ApiResponse<AiKeyResponse> key(@PathVariable Long version, HttpServletRequest request, HttpServletResponse response) {
        response.setHeader(HttpHeaders.CACHE_CONTROL, "no-store");
        return ApiResponse.success(service.keyFor(version, request.getRemoteAddr()));
    }
}
