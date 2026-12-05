package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.document.dto.DocumentUnit;
import com.telescope.research.document.dto.DocumentUnitText;
import com.telescope.research.infra.retrieval.RetrievalClient;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.regex.Pattern;

/** 공용 문서(공시·IR)의 원문 조회(#436). 권한은 {@link DocumentService}가 확인하고 원문은 retrieval이 읽는다. */
@Service
@RequiredArgsConstructor
public class DocumentUnitService {

    private static final Pattern UNIT_ID = Pattern.compile("[sp][0-9]{1,6}");

    private final DocumentService documentService;
    private final RetrievalClient retrieval;

    /** 원문 단위 목록. 사용자가 올린 문서는 저장된 원문이 없어 빈 목록이다. */
    public List<DocumentUnit> units(Long userId, Long documentId) {
        return documentService.docVersion(userId, documentId).map(retrieval::documentUnits).orElse(List.of());
    }

    /** 원문 단위 하나의 본문. 없으면 {@code C002}. */
    public DocumentUnitText unit(Long userId, Long documentId, String unitId) {
        return documentService.docVersion(userId, documentId)
                .filter(v -> UNIT_ID.matcher(unitId).matches())
                .map(v -> retrieval.documentUnit(v, unitId))
                .orElseThrow(() -> new BusinessException(ErrorCode.RESOURCE_NOT_FOUND));
    }
}
