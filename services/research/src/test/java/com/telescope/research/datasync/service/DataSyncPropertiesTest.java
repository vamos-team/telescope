package com.telescope.research.datasync.service;

import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.MapConfigurationPropertySource;

import java.time.Duration;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 적재 설정 확인. 대상 회사는 설정이 아니라 회사 표에서 읽는다(#899, {@code CompanyCatalogTest}). */
class DataSyncPropertiesTest {

    @Test
    void 만료_시간이_없으면_1시간이고_0_이하면_기동하지_않는다() {
        assertThat(new DataSyncProperties(5).staleAfter()).isEqualTo(Duration.ofHours(1));
        assertThat(new DataSyncProperties(5, Duration.ofMinutes(90)).staleAfter()).isEqualTo(Duration.ofMinutes(90));
        assertThatThrownBy(() -> new DataSyncProperties(5, Duration.ZERO))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("stale-after");
    }

    @Test
    void 연도가_1보다_작으면_기동하지_않는다() {
        assertThatThrownBy(() -> new DataSyncProperties(0))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("years");
    }

    @Test
    void 설정의_stale_after를_읽는다() {
        DataSyncProperties properties = new Binder(new MapConfigurationPropertySource(Map.of(
                "app.datasync.stale-after", "PT2H")))
                .bind("app.datasync", DataSyncProperties.class).get();

        assertThat(properties.staleAfter()).isEqualTo(Duration.ofHours(2));
        assertThat(properties.years()).isEqualTo(5);
    }

    @Test
    void 예전_회사_설정이_남아_있어도_읽지_않고_기동한다() {
        // 대상 회사는 회사 표에서 읽는다(#899). 배포 설정에 DATASYNC_CORP_CODES가 남아 있어도 기동은 그대로다
        DataSyncProperties properties = new Binder(new MapConfigurationPropertySource(Map.of(
                "app.datasync.corp-codes", "00159023,00190321",
                "app.datasync.company-names.00159023", "SKT")))
                .bindOrCreate("app.datasync", DataSyncProperties.class);

        assertThat(properties.years()).isEqualTo(5);
    }
}
