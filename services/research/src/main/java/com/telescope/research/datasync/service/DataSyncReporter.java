package com.telescope.research.datasync.service;

import com.telescope.research.datasync.entity.DataSyncRun;
import com.telescope.research.datasync.repository.DataSyncRunRepository;
import com.telescope.research.infra.slack.SlackMessage;
import com.telescope.research.infra.slack.SlackNotifier;
import com.telescope.research.job.entity.JobStatus;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.Clock;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Map;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;

/**
 * 끝난 적재 실행의 결과를 슬랙으로 한 번씩 알린다. 작업을 끝내는 길이 여럿(결과 확인, 관리자 조회, 시작 거절)이라
 * 끝나는 순간이 아니라 "끝났는데 아직 알리지 않은 실행"을 주기적으로 찾아 보낸다.
 *
 * <p>서버가 여러 대여도 한 번만 보내도록 보내기 전에 실행 행에 알린 시각을 먼저 남긴다(먼저 남긴 쪽만 보낸다).
 * 보내지 못하면 그 표시를 지워 다음 확인 때 다시 보낸다. 슬랙 문제가 적재 처리에 영향을 주지 않도록 예외는 올리지 않는다.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DataSyncReporter {

    private static final DateTimeFormatter TODAY = DateTimeFormatter.ofPattern("M월 d일", Locale.KOREAN);
    private static final DateTimeFormatter LAST_RUN = DateTimeFormatter.ofPattern("M월 d일 HH:mm", Locale.KOREAN);
    private static final Set<JobStatus> FINISHED = Set.of(JobStatus.SUCCEEDED, JobStatus.FAILED);

    private final DataSyncRunRepository runRepository;
    private final DataSyncService dataSyncService;
    private final SlackNotifier notifier;
    private final TransactionTemplate tx;
    private final Clock clock;

    /**
     * 끝났지만 알리지 않은 실행을 모두 알린다.
     *
     * @return 슬랙으로 보낸 실행 수
     */
    public int reportFinished() {
        List<DataSyncRun> pending = runRepository.findUnnotified(FINISHED);
        int sent = 0;
        for (DataSyncRun run : pending) {
            if (report(run)) {
                sent++;
            }
        }
        return sent;
    }

    /**
     * 오늘 적재 실행 기록이 하나도 없으면 슬랙으로 알린다. 예약 시각 뒤 한참 지난 때 부른다. 진행 중인 실행도 기록이라 알리지 않는다.
     *
     * @return 알렸으면 true
     */
    public boolean reportMissingToday() {
        LocalDate today = LocalDate.now(clock);
        Optional<DataSyncRun> latest = runRepository.findTopByOrderByIdDesc();
        if (latest.isPresent() && !latest.get().getCreatedAt().toLocalDate().isBefore(today)) {
            return false;
        }
        String last = latest.map(r -> "#" + r.getId() + " (" + r.getCreatedAt().format(LAST_RUN) + ")").orElse("없음");
        String todayText = today.format(TODAY);
        try {
            notifier.send(new SlackMessage(
                    "[데이터 적재] 오늘(" + todayText + ") 예약 적재가 실행된 기록이 없습니다. 마지막 실행: " + last,
                    List.of(Map.of("type", "header", "text", Map.of("type", "plain_text", "text", "데이터 적재 기록 없음")),
                            Map.of("type", "section", "text", Map.of("type", "mrkdwn", "text",
                                    "오늘(" + todayText + ") 매일 03:00 예약 적재(DART 공시·뉴스·시세를 받아 새 판을 만드는 작업)가 "
                                            + "실행된 기록이 없습니다. research 서버의 스케줄러가 돌지 않았는지 확인해 주세요.")),
                            Map.of("type", "section", "fields", List.of(
                                    Map.of("type", "mrkdwn", "text", "*마지막 실행*\n" + last))))));
            return true;
        } catch (RuntimeException e) {
            log.warn("적재 기록 없음 슬랙 알림 실패: reason={}", e.getClass().getSimpleName());
            return false;
        }
    }

    private boolean report(DataSyncRun run) {
        Integer claimed = tx.execute(status -> runRepository.claimNotification(run.getId(), LocalDateTime.now(clock)));
        if (claimed == null || claimed == 0) {
            return false;
        }
        try {
            notifier.send(DataSyncReportMessage.format(dataSyncService.describe(run), DataSyncJson.readReport(run.getReport())));
            return true;
        } catch (RuntimeException e) {
            log.warn("적재 결과 슬랙 알림 실패, 다음 확인 때 다시 보냄: runId={}, reason={}", run.getId(), e.getClass().getSimpleName());
            release(run);
            return false;
        }
    }

    private void release(DataSyncRun run) {
        try {
            tx.executeWithoutResult(status -> runRepository.releaseNotification(run.getId()));
        } catch (RuntimeException e) {
            log.warn("적재 결과 알림 표시를 되돌리지 못함: runId={}, reason={}", run.getId(), e.getClass().getSimpleName());
        }
    }
}
