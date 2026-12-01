package com.telescope.research.job.controller;

import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.response.ApiResponse;
import com.telescope.research.job.dto.JobResponse;
import com.telescope.research.job.service.JobAccessService;
import com.telescope.research.job.service.JobService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/jobs")
@RequiredArgsConstructor
public class JobController {

    private final JobService jobService;
    private final JobAccessService jobAccess;
    private final CurrentUserProvider currentUser;

    /**
     * 작업 상태를 조회한다. 작업의 대상 기준으로 볼 수 있는 사람만 본다(#151): 업로드·분석·질문 생성은 그 캔버스를 볼 수 있는
     * 사람, 재무 데이터 적재는 관리자. 권한을 먼저 확인한 뒤 조회하므로, 권한 없는 조회는 ai를 부르거나 시작 요청을
     * 다시 보내지 않는다. 로그인이 필요하다(토큰이 없거나 틀리면 {@code 401}, #34).
     */
    @GetMapping("/{id}")
    public ApiResponse<JobResponse> getJob(@PathVariable Long id) {
        jobAccess.requireView(id, currentUser.currentUserId(), currentUser.isAdmin());
        return ApiResponse.success(jobService.getJob(id));
    }
}
