package com.telescope.common.event;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class TopicsTest {

    @Test
    void 도메인과_이벤트로_규약의_이름을_만든다() {
        assertThat(Topics.of("job", "requested")).isEqualTo("telescope.job.requested");
        assertThat(Topics.of("canvas", "events-committed")).isEqualTo("telescope.canvas.events-committed");
    }

    @ParameterizedTest
    @ValueSource(strings = {"job.requested", "telescope.job", "telescope.Job.requested", "telescope.job.requested.v2",
            "other.job.requested", "telescope.1job.requested", "telescope.job.", "telescope.job_x.requested"})
    void 규약에_맞지_않는_이름은_거절한다(String topic) {
        assertThat(Topics.isValid(topic)).isFalse();
    }

    @Test
    void 잘못된_도메인으로는_만들_수_없다() {
        assertThatThrownBy(() -> Topics.of("Job", "requested")).isInstanceOf(IllegalArgumentException.class);
        assertThat(Topics.isValid(null)).isFalse();
    }
}
