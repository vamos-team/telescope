package com.telescope.research.document.service;

import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.research.document.dto.DocumentUnit;
import com.telescope.research.document.dto.DocumentUnitText;
import com.telescope.research.infra.retrieval.RetrievalClient;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/** 원문 조회의 권한 확인과 업로드 문서 처리. */
class DocumentUnitServiceTest {

    DocumentService documents = mock(DocumentService.class);
    RetrievalClient retrieval = mock(RetrievalClient.class);
    DocumentUnitService service = new DocumentUnitService(documents, retrieval);

    @Test
    void 공용_문서는_내용_버전으로_원문을_읽는다() {
        when(documents.docVersion(7L, 1L)).thenReturn(Optional.of("dart:1@a"));
        when(retrieval.documentUnits("dart:1@a")).thenReturn(List.of(new DocumentUnit("s2", "개요", null)));
        when(retrieval.documentUnit("dart:1@a", "s2")).thenReturn(new DocumentUnitText("s2", "개요", null, "본문", List.of()));

        assertThat(service.units(7L, 1L)).extracting(DocumentUnit::unitId).containsExactly("s2");
        assertThat(service.unit(7L, 1L, "s2").text()).isEqualTo("본문");
    }

    @Test
    void 업로드_문서는_목록이_비고_본문은_없다() {
        when(documents.docVersion(7L, 1L)).thenReturn(Optional.empty());

        assertThat(service.units(7L, 1L)).isEmpty();
        assertNotFound("s2");
        verifyNoInteractions(retrieval);
    }

    @Test
    void 번호_형식이_틀리면_조회하지_않는다() {
        when(documents.docVersion(7L, 1L)).thenReturn(Optional.of("dart:1@a"));

        assertNotFound("x1");
        verify(retrieval, never()).documentUnit(any(), any());
    }

    @Test
    void 볼_권한이_없으면_조회하지_않는다() {
        when(documents.docVersion(7L, 1L)).thenThrow(new BusinessException(ErrorCode.CANVAS_ACCESS_DENIED));

        assertThatThrownBy(() -> service.units(7L, 1L)).isInstanceOf(BusinessException.class);
        verifyNoInteractions(retrieval);
    }

    private void assertNotFound(String unitId) {
        assertThatThrownBy(() -> service.unit(7L, 1L, unitId)).extracting("errorCode").isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }
}
