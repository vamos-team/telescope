package com.telescope.common.exception;

import lombok.Getter;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;

@Getter
@RequiredArgsConstructor
public enum ErrorCode {

    INVALID_INPUT(HttpStatus.BAD_REQUEST, "C001", "입력값이 올바르지 않습니다."),
    RESOURCE_NOT_FOUND(HttpStatus.NOT_FOUND, "C002", "요청한 리소스를 찾을 수 없습니다."),
    METHOD_NOT_ALLOWED(HttpStatus.METHOD_NOT_ALLOWED, "C003", "지원하지 않는 HTTP 메서드입니다."),
    // 고유해야 하는 값이 이미 있음(대상 회사 고유번호·짧은 이름·별칭 등, #902)
    DUPLICATE_VALUE(HttpStatus.CONFLICT, "C004", "이미 있는 값입니다."),
    JOB_INVALID_TRANSITION(HttpStatus.CONFLICT, "J001", "허용되지 않는 작업 상태 전이입니다."),
    // 인증·인가 (docs/backend/api-spec.md 2장, #34)
    LOGIN_FAILED(HttpStatus.UNAUTHORIZED, "A001", "사번 또는 비밀번호가 올바르지 않습니다."),
    UNAUTHENTICATED(HttpStatus.UNAUTHORIZED, "A002", "인증이 필요합니다."),
    TOKEN_EXPIRED(HttpStatus.UNAUTHORIZED, "A003", "인증이 만료되었습니다."),
    ACCESS_DENIED(HttpStatus.FORBIDDEN, "A004", "권한이 없습니다."),
    EMPLOYEE_NO_DUPLICATED(HttpStatus.CONFLICT, "A005", "이미 가입된 사번입니다."),
    // 연속 로그인 실패로 잠김(#164). 남은 시간은 Retry-After 헤더(초)로 알린다
    LOGIN_LOCKED(HttpStatus.TOO_MANY_REQUESTS, "A006", "로그인을 여러 번 실패해 잠시 잠겼습니다. 잠시 후 다시 시도해 주세요."),
    // 가입은 했지만 관리자 승인 전(#228). 비밀번호가 맞을 때만 이 코드로 알린다
    ACCOUNT_PENDING_APPROVAL(HttpStatus.FORBIDDEN, "A007", "관리자 승인을 기다리고 있습니다. 승인 후 로그인할 수 있습니다."),
    // 관리자가 가입을 거절함(#515). 비밀번호가 맞을 때만 알린다. 같은 사번으로 다시 가입 신청할 수 있다
    ACCOUNT_REJECTED(HttpStatus.FORBIDDEN, "A008", "가입이 거절되었습니다. 같은 사번으로 다시 가입 신청할 수 있습니다."),
    // 관리자가 내보낸(강퇴) 계정(#515). 비밀번호가 맞을 때만 알린다. 같은 사번으로 다시 가입 신청할 수 있다
    ACCOUNT_REMOVED(HttpStatus.FORBIDDEN, "A009", "이용이 중지된 계정입니다. 같은 사번으로 다시 가입 신청할 수 있습니다."),
    // 회원 상태 때문에 거절·강퇴할 수 없음(#515). 예: 승인된 회원을 거절, 관리자·본인을 강퇴
    MEMBER_STATUS_CONFLICT(HttpStatus.CONFLICT, "A010", "지금 회원 상태에서는 할 수 없습니다."),
    /** 리프레시 토큰이 없거나 만료 · 폐기됨(#541). 비밀번호로 다시 로그인해야 한다 */
    REFRESH_TOKEN_INVALID(HttpStatus.UNAUTHORIZED, "A011", "로그인이 만료되었습니다. 다시 로그인해 주세요."),
    CANVAS_ACCESS_DENIED(HttpStatus.FORBIDDEN, "K001", "이 캔버스를 볼 권한이 없습니다."),
    CANVAS_EDIT_DENIED(HttpStatus.FORBIDDEN, "K002", "이 캔버스를 수정할 권한이 없습니다."),
    CANVAS_TEXT_CONFLICT(HttpStatus.CONFLICT, "K003", "다른 사람이 먼저 글을 고쳤습니다."),
    // 메모(메모 카드·카드 메모·선 메모)는 단 사람만 고치고 지운다. 소유자도 예외 없음(#170)
    CANVAS_MEMO_NOT_MINE(HttpStatus.FORBIDDEN, "K004", "다른 사람이 단 메모는 고치거나 지울 수 없습니다."),
    // 도장은 찍은 사람만 옮기고 지운다. 소유자도 예외 없음(#763)
    CANVAS_STAMP_NOT_MINE(HttpStatus.FORBIDDEN, "K005", "다른 사람이 찍은 도장은 옮기거나 크기를 바꾸거나 지울 수 없습니다."),
    DOCUMENT_UPLOAD_REJECTED(HttpStatus.BAD_REQUEST, "D001", "올릴 수 없는 파일입니다."),
    /** 네이버 뉴스 실시간 검색·기사 고르기(#686). 수집 서버가 아니거나 네이버 키가 없거나 네이버 · 내부 호출이 실패했다. */
    NEWS_LIVE_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE, "D002", "뉴스 실시간 검색을 지금 쓸 수 없습니다."),
    /** 네이버 뉴스 실시간 검색·기사 고르기(#686). 사용자별 요청 빈도 제한을 넘었다. */
    NEWS_LIVE_TOO_MANY(HttpStatus.TOO_MANY_REQUESTS, "D003", "요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요."),
    FILING_TABLE_GONE(HttpStatus.GONE, "F001", "정정공시로 대체된 표입니다."),
    FINANCIAL_DATA_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE, "F002", "재무 자료를 조회할 수 없습니다. 잠시 후 다시 시도해 주세요."),
    // 분석 당시 차트(#482). 분석에 판이 없거나 그 판 파일이 지워져 다시 시도해도 열 수 없다(일시 장애 F002와 구분)
    ANALYSIS_FINANCIAL_DATA_GONE(HttpStatus.GONE, "F003", "분석 당시 재무 자료를 볼 수 없습니다."),
    // 질문 생성(#219). 근거가 충분한 주장만 넘기므로 하나도 없으면 시작하지 않는다(전체 결과로 되돌리지 않음, A10)
    PREDICTION_NO_SUPPORTED_CLAIM(HttpStatus.CONFLICT, "P001", "근거가 충분한 주장이 없습니다."),
    PREDICTION_ANALYSIS_NOT_DONE(HttpStatus.CONFLICT, "P002", "검토가 아직 끝나지 않았습니다."),
    // 예측 평가(#289). 평가할 질문 결과가 없거나, 평가 기간(평가 분기가 끝난 다음 날부터)이 아직 시작되지 않음
    EVALUATION_NO_PREDICTION(HttpStatus.CONFLICT, "P003", "평가할 예상 질문이 없습니다. 질문을 먼저 생성해 주세요."),
    EVALUATION_NOT_READY(HttpStatus.CONFLICT, "P004", "다음 분기 자료가 아직 없습니다."),
    /** 애널리스트 Agent 시작(#657). 예측모델 입력(재무 격자)이 판에서 나오므로 판 없이 보내지 않는다. */
    ANALYST_VIEW_NO_DATA_VERSION(HttpStatus.CONFLICT, "P005", "재무 데이터가 아직 준비되지 않아 애널리스트 Agent를 실행할 수 없습니다."),
    /** 둘러보기 연간 결과를 캔버스로 옮기기(#679). 결과가 아직 없다(만드는 중이거나 실패). */
    ANALYST_INSIGHT_NOT_READY(HttpStatus.CONFLICT, "P006", "연간 애널리스트 Agent 결과가 아직 없습니다."),
    /** 둘러보기 연간 결과를 캔버스로 옮기기(#679). 결과의 기준 시점이 캔버스 기준 시점보다 뒤다. */
    ANALYST_INSIGHT_AFTER_CANVAS(HttpStatus.CONFLICT, "P007", "캔버스 기준 시점보다 뒤의 연간 결과는 옮길 수 없습니다."),
    /** 관리자 AI 설정(#986). 키 등록·제공자 변경·끄기 전 비밀번호 재확인이 틀렸다. 로그인과 같은 잠금 규칙으로 센다(auth) */
    PASSWORD_MISMATCH(HttpStatus.FORBIDDEN, "S001", "비밀번호가 올바르지 않습니다."),
    /** 관리자 AI 설정(#986). KMS 키가 설정되지 않아 API 키를 암호화할 수 없다(D4). env 설정으로만 돈다 */
    AI_SETTING_ENCRYPTION_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE, "S002", "API 키 암호화 설정이 없어 키를 등록할 수 없습니다."),
    /** 관리자 AI 설정(#986). 처음 켤 때나 제공자를 바꿀 때 API 키를 넣지 않았다(키는 제공자마다 다르다) */
    AI_SETTING_KEY_REQUIRED(HttpStatus.BAD_REQUEST, "S003", "API 키를 입력해 주세요."),
    /** 관리자 AI 설정(#986). 비밀번호를 확인할 auth 서비스나 연결 확인을 할 ai 서비스에 닿지 못했다 */
    AI_SETTING_DEPENDENCY_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE, "S004", "지금 확인할 수 없습니다. 잠시 후 다시 시도해 주세요."),
    /** 관리자 AI 설정(#986). 화면이 읽은 뒤 다른 관리자가 먼저 설정을 바꿨다. 다시 불러와 저장한다 */
    AI_SETTING_CHANGED(HttpStatus.CONFLICT, "S005", "다른 관리자가 먼저 설정을 바꿨습니다. 새로 불러온 뒤 다시 저장해 주세요."),
    INTERNAL_SERVER_ERROR(HttpStatus.INTERNAL_SERVER_ERROR, "C999", "서버 내부 오류가 발생했습니다.");

    private final HttpStatus status;
    private final String code;
    private final String message;

    public static ErrorCode from(HttpStatusCode status) {
        return switch (status.value()) {
            case 404 -> RESOURCE_NOT_FOUND;
            case 405 -> METHOD_NOT_ALLOWED;
            default -> status.is4xxClientError() ? INVALID_INPUT : INTERNAL_SERVER_ERROR;
        };
    }
}
