package com.telescope.canvas.canvas.controller;

import com.telescope.canvas.canvas.dto.CanvasAccessResponse;
import com.telescope.canvas.canvas.dto.CanvasSnapshotResponse;
import com.telescope.canvas.canvas.entity.Canvas;
import com.telescope.canvas.canvas.service.CanvasAccessService;
import com.telescope.canvas.canvas.service.CanvasService;
import com.telescope.common.response.ApiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/internal/v1/canvases")
@RequiredArgsConstructor
public class InternalCanvasController {

    private final CanvasAccessService canvasAccess;
    private final CanvasService canvasService;

    /** 이 사람의 권한(다른 서비스가 권한을 확인할 때). 권한이 없으면 {@code role}이 {@code null}. */
    @GetMapping("/{canvasId}/access")
    public ApiResponse<CanvasAccessResponse> access(@PathVariable Long canvasId, @RequestParam Long userId) {
        Canvas canvas = canvasAccess.loadActive(canvasId);
        return ApiResponse.success(new CanvasAccessResponse(true, canvasAccess.roleOf(canvas, userId).orElse(null)));
    }

    /** 분석용 캔버스 상태(research가 분석을 시작할 때). 이 사람에게 보기 권한 이상이 있어야 한다. */
    @GetMapping("/{canvasId}/snapshot")
    public ApiResponse<CanvasSnapshotResponse> snapshot(@PathVariable Long canvasId, @RequestParam Long userId) {
        return ApiResponse.success(canvasService.snapshot(canvasId, userId));
    }
}
