package com.telescope.research.document.entity;

import com.telescope.common.entity.BaseTimeEntity;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.LocalDate;

/**
 * 문서의 버전. 실제 파일(저장소 키)과 발행 정보를 가진다.
 *
 * <p>불변이다. 모든 값이 만들 때 정해지고 이후 바뀌지 않는다(루트 {@code AGENTS.md} 4번).
 * 자료 준비 상태는 여기 두지 않고 {@code jobId}의 {@code Job.status}에서 읽는다. 파싱 결과는
 * {@link DocumentPreparationResult}에 따로 쌓는다. 스키마는 {@code V4}, {@code V11}, {@code V23}.
 *
 * <p>업로드 문서는 {@code fileStorageKey}, 공용 문서(공시·IR, #288)는 {@code docVersion}을 가진다(DB 검사 {@code ck_document_version_kind}).
 *
 * <p>{@code jobId}, {@code uploadedBy}, {@code canvasId}는 다른 도메인(job, user, canvas)의 ID라 연관관계 대신 숫자로 둔다.
 */
@Getter
@Entity
@Table(name = "document_version")
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DocumentVersion extends BaseTimeEntity {

    /** 사용자 업로드 문서의 출처 값. */
    public static final String UPLOAD_SOURCE = "사내 업로드";

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "document_id", nullable = false)
    private Document document;

    @Column(nullable = false)
    private Long jobId;

    /** 올린 사용자. 수집된 공용 문서는 비어 있다. */
    private Long uploadedBy;

    /** 업로드 문서가 속한 캔버스. 공용 문서는 비어 있다. */
    private Long canvasId;

    @Column(nullable = false)
    private int versionNo;

    @Column(nullable = false)
    private LocalDate publishedDate;

    @Column(nullable = false)
    private String source;

    /** 업로드 원본의 저장소 키. 공용 문서는 원본이 backend 저장소에 없어 비어 있다(#288, V23). */
    @Column(length = 500)
    private String fileStorageKey;

    /**
     * 공용 문서의 내용 버전 {@code 문서 키@지문}. ChromaDB 조각과 DuckDB 원문 표에 같은 값이 붙어 있어 retrieval이 이 값으로
     * 그 버전만 찾는다(#325). 업로드 문서는 비어 있다.
     */
    @Column(length = 255)
    private String docVersion;

    /** 공용 문서 원본 파일의 sha256. 원본을 다시 받았을 때 같은 파일인지 확인하는 데 쓴다. 업로드 문서는 비어 있다. */
    @Column(length = 64)
    private String sha256;

    private DocumentVersion(Document document, Long jobId, Long uploadedBy, Long canvasId, int versionNo,
                            LocalDate publishedDate, String source, String fileStorageKey, String docVersion,
                            String sha256) {
        this.document = document;
        this.jobId = jobId;
        this.uploadedBy = uploadedBy;
        this.canvasId = canvasId;
        this.versionNo = versionNo;
        this.publishedDate = publishedDate;
        this.source = source;
        this.fileStorageKey = fileStorageKey;
        this.docVersion = docVersion;
        this.sha256 = sha256;
    }

    /** 캔버스에서 올린 문서의 첫 버전을 만든다. 출처는 {@link #UPLOAD_SOURCE}. */
    public static DocumentVersion upload(Document document, Long jobId, Long uploadedBy, Long canvasId,
                                         LocalDate publishedDate, String fileStorageKey) {
        return new DocumentVersion(document, jobId, uploadedBy, canvasId, 1, publishedDate, UPLOAD_SOURCE, fileStorageKey,
                null, null);
    }

    /**
     * 적재 배치가 넣은 공용 문서의 버전을 만든다. 내용 버전 하나에 버전 하나다({@code uk_document_version_doc_version}).
     *
     * @param jobId 처음 등록한 적재 작업. 다음 배치가 같은 내용 버전을 다시 넣어도 바꾸지 않는다
     */
    public static DocumentVersion publicOf(Document document, Long jobId, int versionNo, LocalDate publishedDate,
                                           String source, String docVersion, String sha256) {
        return new DocumentVersion(document, jobId, null, null, versionNo, publishedDate, source, null, docVersion, sha256);
    }

    /** 사용자가 올린 문서인지. */
    public boolean isUploaded() {
        return uploadedBy != null;
    }
}
