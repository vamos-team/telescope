package com.telescope.research.document.controller;

import com.telescope.research.document.dto.DocumentListItem;
import com.telescope.research.document.dto.DocumentView;
import com.telescope.research.document.dto.NewsDocumentResponse;
import com.telescope.research.document.dto.DocumentUploadCommand;
import com.telescope.research.document.dto.DocumentUploadResponse;
import com.telescope.research.document.dto.DocumentUnit;
import com.telescope.research.document.dto.DocumentUnitText;
import com.telescope.research.document.service.DocumentService;
import com.telescope.research.document.service.DocumentUnitService;
import com.telescope.research.document.service.NewsDocumentService;
import com.telescope.research.document.service.PublicDocumentListService;
import com.telescope.common.auth.CurrentUserProvider;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.response.ApiResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.time.LocalDate;
import java.util.List;

/**
 * 문서 업로드와 조회. 규약은 {@code docs/backend/api-spec.md}의 문서 업로드 절.
 */
@RestController
@RequestMapping("/api/v1/documents")
@RequiredArgsConstructor
public class DocumentController {

    private final DocumentService documentService;
    private final PublicDocumentListService listService;
    private final NewsDocumentService newsService;
    private final DocumentUnitService unitService;
    private final CurrentUserProvider currentUser;

    /**
     * 캔버스에 파일 하나를 올린다({@code multipart/form-data}). 자료 준비가 끝나면 {@code GET /documents/{id}}로 카드 데이터를 받는다.
     *
     * @param file          파일 하나
     * @param canvasId      문서가 속할 캔버스
     * @param company       회사
     * @param publishedDate 발행일({@code yyyy-MM-dd}). 없으면 올린 날
     */
    @PostMapping(path = "/uploads", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.ACCEPTED)
    public ApiResponse<DocumentUploadResponse> upload(
            @RequestPart("file") MultipartFile file,
            @RequestParam("canvasId") Long canvasId,
            @RequestParam("company") String company,
            @RequestParam(value = "publishedDate", required = false)
            @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate publishedDate) {
        Long userId = currentUser.currentUserId();
        DocumentUploadCommand command = new DocumentUploadCommand(
                canvasId, company, publishedDate, file.getOriginalFilename(), file.getSize());
        try (InputStream content = file.getInputStream()) {
            return ApiResponse.success(documentService.upload(userId, command, content));
        } catch (IOException e) {
            throw new UncheckedIOException("업로드 파일을 읽지 못했습니다.", e);
        }
    }

    /**
     * 적재된 공용 문서(공시·IR) 목록과 검색(#366), 뉴스(#611). 사용자가 올린 문서는 나오지 않는다.
     *
     * @param kind    문서 종류({@code dart, ir, prelim, ar, news}). 쉼표로 여러 개. 없으면 전체
     * @param company 회사. 없으면 전체
     * @param q       검색어(회사 이름, 제목). 없으면 전체
     */
    @GetMapping
    public ApiResponse<List<DocumentListItem>> list(@RequestParam(required = false) List<String> kind,
                                                    @RequestParam(required = false) String company,
                                                    @RequestParam(required = false) String q) {
        return ApiResponse.success(listService.list(kind, company, q));
    }

    /**
     * 문서 하나. 업로드 문서는 그 캔버스 권한자만 본다. {@code news:{articleId}}는 활성 판의 뉴스 기사다(#611).
     * 화면은 ID를 인코딩해 보낸다({@code news%3A...}).
     *
     * @throws BusinessException 숫자도 뉴스 ID도 아니면 {@code C001}, 없는 문서·기사면 {@code C002}
     */
    @GetMapping("/{id}")
    public ApiResponse<DocumentView> get(@PathVariable String id) {
        Long userId = currentUser.currentUserId();   // 뉴스도 로그인한 사용자만 본다(로그인 전이면 여기서 401)
        if (id.startsWith(NewsDocumentResponse.ID_PREFIX)) {
            return ApiResponse.success(newsService.get(id.substring(NewsDocumentResponse.ID_PREFIX.length())));
        }
        return ApiResponse.success(documentService.get(userId, documentId(id)));
    }

    /** 공시·IR 원문을 절(공시)·쪽(IR)으로 나눈 목록(#436). 업로드 문서와 뉴스는 빈 목록이다. */
    @GetMapping("/{id}/units")
    public ApiResponse<List<DocumentUnit>> units(@PathVariable String id) {
        Long userId = currentUser.currentUserId();
        if (id.startsWith(NewsDocumentResponse.ID_PREFIX)) {
            return ApiResponse.success(List.of());
        }
        return ApiResponse.success(unitService.units(userId, documentId(id)));
    }

    /** 원문 한 단위의 본문. 뉴스에는 원문 단위가 없어 {@code C002}다. */
    @GetMapping("/{id}/units/{unitId}")
    public ApiResponse<DocumentUnitText> unit(@PathVariable String id, @PathVariable String unitId) {
        Long userId = currentUser.currentUserId();
        if (id.startsWith(NewsDocumentResponse.ID_PREFIX)) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND);
        }
        return ApiResponse.success(unitService.unit(userId, documentId(id), unitId));
    }

    /** 숫자 문서 ID. 숫자가 아니면 이전처럼 형식 오류({@code C001})다. */
    private static Long documentId(String id) {
        try {
            return Long.valueOf(id);
        } catch (NumberFormatException e) {
            throw new BusinessException(ErrorCode.INVALID_INPUT);
        }
    }
}
