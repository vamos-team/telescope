package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.UserRef;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

class RemotePresenceTest {

    RemotePresence presence = new RemotePresence();
    UserRef kim = new UserRef(1L, "김", "팀");
    UserRef lee = new UserRef(2L, "이", "팀");

    @Test
    void 파드별로_들어옴과_나감을_기억하고_한_사람은_한_번만_센다() {
        presence.join("a", 10L, kim, 0);
        presence.join("b", 10L, kim, 0);
        presence.join("b", 10L, lee, 0);

        assertThat(presence.users(10L)).containsExactly(kim, lee);

        presence.leave("a", 10L, kim.id(), 0);
        assertThat(presence.isPresent(10L, kim.id())).isTrue(); // b에 아직 있다

        presence.leave("b", 10L, kim.id(), 0);
        assertThat(presence.isPresent(10L, kim.id())).isFalse();
        assertThat(presence.users(99L)).isEmpty();
    }

    @Test
    void 전체_목록으로_바꾸고_빈_목록이면_파드를_지운다() {
        presence.join("a", 10L, kim, 0);

        presence.replace("a", Map.of(20L, List.of(lee)), 0);
        assertThat(presence.isPresent(10L, kim.id())).isFalse();
        assertThat(presence.entriesOf("a")).containsExactly(new RemotePresence.Entry(20L, lee));

        presence.replace("a", Map.of(), 0);
        assertThat(presence.entriesOf("a")).isEmpty();
    }

    @Test
    void 소식이_끊긴_파드만_지우고_그_파드의_접속자를_돌려준다() {
        presence.join("old", 10L, kim, 0);
        presence.join("fresh", 10L, lee, RemotePresence.TTL_NANOS);

        List<RemotePresence.Entry> removed = presence.expire(RemotePresence.TTL_NANOS + 1);

        assertThat(removed).containsExactly(new RemotePresence.Entry(10L, kim));
        assertThat(presence.users(10L)).containsExactly(lee);
    }
}
