package com.telescope.research.datasync.service;

import org.junit.jupiter.api.Test;

import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.MapConfigurationPropertySource;

import java.time.Duration;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/** 적재 설정의 회사 이름 대응 확인(#288). 대상 회사는 모두 이름이 있어야 기동한다. */
class DataSyncPropertiesTest {

    @Test
    void 대상_회사가_모두_이름이_있으면_기동한다() {
        DataSyncProperties properties = new DataSyncProperties(List.of("00159023"), 5, Map.of("00159023", "SKT"), Map.of());

        assertThat(properties.companyNames()).containsEntry("00159023", "SKT");
    }

    @Test
    void 대상_회사가_없으면_이름이_없어도_기동한다() {
        assertThat(new DataSyncProperties(List.of(), 5, null, null).companyNames()).isEmpty();
    }

    @Test
    void 이름이_없거나_공백뿐인_대상_회사가_있으면_기동하지_않는다() {
        assertThatThrownBy(() -> new DataSyncProperties(List.of("00159023", "00190321"), 5, Map.of("00159023", "SKT"), Map.of()))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("00190321");
        assertThatThrownBy(() -> new DataSyncProperties(List.of("00159023"), 5, Map.of("00159023", " "), Map.of()))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("00159023");
    }

    @Test
    void 별칭은_짧은_이름_자신과_설정_별칭을_소문자로_대응한다() {
        DataSyncProperties properties = new DataSyncProperties(List.of("00159023"), 5,
                Map.of("00159023", "SKT"), Map.of("SKT", List.of("SK텔레콤")));

        assertThat(properties.aliasToName())
                .containsEntry("skt", "SKT")
                .containsEntry("sk텔레콤", "SKT");
    }

    @Test
    void 만료_시간이_없으면_1시간이고_0_이하면_기동하지_않는다() {
        assertThat(new DataSyncProperties(List.of(), 5, null, null).staleAfter()).isEqualTo(Duration.ofHours(1));
        assertThat(new DataSyncProperties(List.of(), 5, null, null, Duration.ofMinutes(90)).staleAfter())
                .isEqualTo(Duration.ofMinutes(90));
        assertThatThrownBy(() -> new DataSyncProperties(List.of(), 5, null, null, Duration.ZERO))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("stale-after");
    }

    @Test
    void 설정의_stale_after를_읽는다() {
        DataSyncProperties properties = new Binder(new MapConfigurationPropertySource(Map.of(
                "app.datasync.stale-after", "PT2H")))
                .bind("app.datasync", DataSyncProperties.class).get();

        assertThat(properties.staleAfter()).isEqualTo(Duration.ofHours(2));
        assertThat(properties.years()).isEqualTo(5);
    }
}
