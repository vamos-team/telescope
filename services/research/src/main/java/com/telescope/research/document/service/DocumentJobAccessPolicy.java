package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.document.entity.DocumentVersion;
import com.telescope.research.document.repository.DocumentVersionRepository;
import com.telescope.research.infra.canvas.CanvasClient;
import com.telescope.research.job.entity.JobType;
import com.telescope.research.job.service.JobAccessPolicy;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 자료 준비 작업의 상태는 그 문서를 볼 수 있는 사람이 본다(#151). 캔버스에 올린 문서는 그 캔버스의 보기 권한 이상,
 * 공용 문서(캔버스 없음)는 로그인한 사람 모두다. 문서 조회({@code GET /documents/{id}})와 같은 규칙이다.
 */
@Component
@RequiredArgsConstructor
public class DocumentJobAccessPolicy implements JobAccessPolicy {

    private final DocumentVersionRepository versionRepository;
    private final CanvasClient canvasClient;

    /** 자료 준비 작업을 맡는다. */
    @Override
    public JobType jobType() {
        return JobType.DOCUMENT_PREPARATION;
    }

    /**
     * 작업에 연결된 문서 버전의 캔버스로 확인한다. 연결된 문서 버전이 없으면 판단할 수 없어 거절한다.
     *
     * @throws BusinessException 캔버스를 볼 수 없으면 {@code K001}, 캔버스가 없으면 {@code C002}, 문서 버전이 없으면 {@code A004}
     */
    @Override
    public void requireView(Long jobId, Long userId, boolean admin) {
        DocumentVersion version = versionRepository.findUploadByJobId(jobId)
                .orElseThrow(() -> new BusinessException(ErrorCode.ACCESS_DENIED));
        if (version.getCanvasId() != null) {
            canvasClient.requireView(version.getCanvasId(), userId);
        }
    }
}
